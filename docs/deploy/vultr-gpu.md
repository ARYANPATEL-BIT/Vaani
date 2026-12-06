# Runbook: Vaani on a Vultr GPU server (A16, 8 GB)

Everything runs on one Vultr cloud GPU server: Silero VAD, Whisper large-v3 on the GPU,
and Piper. The language model stays on Groq, with Gemini as the failover (free tiers).
Caddy is the only thing the internet can reach. It serves HTTPS and passes requests to
the app container.

- Files: `Dockerfile.gpu`, `deploy/vultr/docker-compose.yml`, `deploy/vultr/Caddyfile`,
  `deploy/vultr/.env.example`, `deploy/vultr/backup.sh`.
- Why it is built this way: `docs/learning/backend-learning/35-vultr-gpu-deploy.md`.
- Commands marked **PowerShell** run on your PC. Commands marked **bash** run on the
  server over SSH. In the examples, `203.0.113.7` stands for your server's IP.

**The account runs on promotional credit only. Read "Stop the bill" before you create
anything.**

---

## 1. Choose the instance (Vultr console)

1. Go to Deploy, choose **Cloud GPU**, then **NVIDIA A16**, and pick the **8 GB** fractional plan (3 vCPU,
   32 GB RAM). "Fractional" means you get a share of one physical A16 through NVIDIA vGPU.
   Other customers' work can share the same chip.
2. Location: India (Mumbai, Delhi or Bangalore) if the A16 is in stock there, or
   **Singapore** if not. Closer means less network delay on every turn.
3. Image: **Ubuntu** (latest LTS). If Vultr offers an Ubuntu image with the NVIDIA
   driver already installed for this GPU, take it. The driver for a vGPU must match
   Vultr's host, so use theirs rather than installing one yourself.
4. Add your SSH public key (the one your PC uses) and create the instance.
5. Before confirming, **write down the hourly price shown on the deploy page**. This runbook does not
   state a price. Read it from the console.

## 2. First login and the driver

**PowerShell:**

    ssh root@203.0.113.7

**bash:**

    nvidia-smi

You should see an A16 with about 8 GB of memory. Note two numbers in the header: the
**Driver Version**, and the **CUDA Version**. The CUDA Version is the newest CUDA this driver supports.

What happens next depends on that CUDA Version:

- **12.9 or higher:** nothing to do. The image's base (`nvidia/cuda:12.9.1-runtime-ubuntu24.04`) runs as is.
- **12.x below 12.9** (for example 12.4 on driver 550, or 12.8 on driver 570): the CUDA
  base image declares a condition, `NVIDIA_REQUIRE_CUDA`, and the NVIDIA Container Toolkit
  refuses to start a container whose driver does not meet it. The condition is met by
  `cuda>=12.9`, **or** by a datacenter or vGPU driver ("brand" grid, tesla, nvidia, vpc, vws,
  vcs, vapps and others) on driver branch **535, 550, 560, 565 or 570**
  (`docs/findings/vultr-gpu/local_gpu_run_20261206.txt`, run B). So a vGPU guest on one of
  those branches will probably start with nothing changed: just run section 7. Only if
  `docker compose up` fails with `unsatisfied condition: cuda>=12.9`, **first try** adding
  this line to `deploy/vultr/.env` (section 5):

      NVIDIA_DISABLE_REQUIRE=true

  This switches off that start-up check and nothing else. It is valid here because of
  CUDA's *minor version compatibility*: a program built with any CUDA 12.x runs on any
  driver from **525** onward, "with limited feature-set" (NVIDIA, CUDA Compatibility
  guide, minor-version-compatibility.html). The parts we use fit inside that rule:
  - **cuBLAS 12.9** is a CUDA 12 toolkit library, so it is covered by that same rule. It is the
    GPU maths library Whisper loads. The image has no cuDNN: CTranslate2 4.8.2 never loaded it
    (`docs/findings/vultr-gpu/local_gpu_run_20261206.txt`), so cuDNN's own driver
    requirement does not apply.
  - **CTranslate2** is Whisper's engine. Its Linux wheels are built with the CUDA 12.8
    toolkit and contain ready-made GPU code for the A16's architecture (sm_86). Its
    build script lists `86` in `CMAKE_CUDA_ARCHITECTURES`. So nothing has to be compiled
    from PTX by the driver. PTX is the one thing that guide says does not work on older drivers.

  The rule has one limit. A CUDA call that needs a newer driver fails with
  `cudaErrorCallRequiresNewerDriver`. If that happens, it happens at **startup**: the
  server runs one test decode on the GPU before it serves anyone, and refuses to start if
  that fails. So `docker compose logs app` shows it at once, not halfway through a call.
  **Not tested on a vGPU guest or on a driver older than the laptop's.**

  **If that fails**, rebuild on an older CUDA 12 base. Remove `NVIDIA_DISABLE_REQUIRE`
  and set `CUDA_TAG=12.8.1-runtime-ubuntu24.04` in `.env`. Check the tag exists on
  Docker Hub first. 12.8 is the oldest worth trying, because CTranslate2 is built with 12.8.
- **Below 12.0, or `nvidia-smi` fails:** the GPU path will not work. Use Groq speech to
  text (section 9) and tell Vultr support the driver is missing.

## 3. A non-root user, SSH and the firewall (bash, as root)

    adduser vaani
    usermod -aG sudo vaani
    rsync --archive --chown=vaani:vaani ~/.ssh /home/vaani

Check that `ssh vaani@203.0.113.7` works from **PowerShell** in a second window **before** going on.
Then, back in the root session, turn off root and password logins:

    sed -i 's/^#\?PermitRootLogin .*/PermitRootLogin no/; s/^#\?PasswordAuthentication .*/PasswordAuthentication no/' /etc/ssh/sshd_config
    systemctl restart ssh

Firewall: only SSH, HTTP and HTTPS. `443` with no protocol allows TCP and UDP (HTTP/3).

    ufw default deny incoming
    ufw default allow outgoing
    ufw allow 22/tcp
    ufw allow 80/tcp
    ufw allow 443
    ufw enable
    ufw status verbose

One thing ufw does not cover: ports that Docker publishes skip ufw's rules. That is why
`docker-compose.yml` publishes the app on `127.0.0.1:8000` only, and only Caddy on
80/443. Do not change the app's port line to `8000:8000`.

From here on, log in as `vaani`. **PowerShell:** `ssh vaani@203.0.113.7`

## 4. Docker and the NVIDIA Container Toolkit (bash)

Skip a step if `docker --version` or `nvidia-ctk --version` already works (some Vultr GPU
images include them).

Docker from Docker's own apt repository:

    sudo apt-get update
    sudo apt-get install -y ca-certificates curl
    sudo install -m 0755 -d /etc/apt/keyrings
    sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    sudo chmod a+r /etc/apt/keyrings/docker.asc
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
    sudo apt-get update
    sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
    sudo usermod -aG docker vaani

Log out and back in, so the `docker` group applies. The NVIDIA Container Toolkit lets
containers use the GPU:

    curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
    curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list
    sudo apt-get update
    sudo apt-get install -y nvidia-container-toolkit
    sudo nvidia-ctk runtime configure --runtime=docker
    sudo systemctl restart docker

Check that a container can see the GPU. Use a base tag your driver allows (section 2):

    docker run --rm --gpus all nvidia/cuda:12.9.1-base-ubuntu24.04 nvidia-smi

The same table as on the host means the toolkit works.

## 5. Get the code and create `.env` (bash)

Use a **read-only deploy key**: an SSH key that can read this one repository and nothing
else, so a stolen server cannot push code.

    ssh-keygen -t ed25519 -f ~/.ssh/vaani_deploy -N "" -C "vaani-vultr"
    cat ~/.ssh/vaani_deploy.pub

On GitHub: repository **Settings > Deploy keys > Add deploy key**. Paste the line, and
**leave "Allow write access" unticked**. Then:

    printf 'Host github.com\n  IdentityFile ~/.ssh/vaani_deploy\n  IdentitiesOnly yes\n' >> ~/.ssh/config
    git clone git@github.com:ARYANPATEL-BIT/Vaani.git ~/Vaani-OJT
    cd ~/Vaani-OJT
    git checkout dev

Pick the hostname. With sslip.io, the IP with dashes resolves to itself with no signup:
`203-0-113-7.sslip.io`. Create `.env` from the template, readable by you only:

    cd ~/Vaani-OJT/deploy/vultr
    cp .env.example .env
    chmod 600 .env
    nano .env

Fill in every name that has no `#` in front. `.env.example` has a comment on each. For
`VAANI_AUTH__SESSION_SECRET`, generate a value on the server and paste it in:

    openssl rand -base64 48

`.env` is gitignored. Never copy it into the repository, a chat or a screenshot.

## 6. Google sign-in (Google Cloud Console)

Sign-in uses Google's button with a popup that returns an ID token. There is **no
redirect URI** in this app. Open **APIs & Services > Credentials**, then the OAuth 2.0
Web client whose ID is in `.env`. Under **Authorized JavaScript origins**, add:

    https://203-0-113-7.sslip.io

It has no path and no trailing slash, and must be exactly `https://` + `VAANI_HOST`. Save. It can take a
few minutes to apply. If the consent screen is in Testing, each user must also be listed
under **Test users**.

**If Google refuses the sslip.io origin**, use DuckDNS:

1. At duckdns.org, sign in, create a subdomain (e.g. `vaani-demo`), and set its IP to the server's.
2. In `.env`, set `VAANI_HOST=vaani-demo.duckdns.org`.
3. Add `https://vaani-demo.duckdns.org` as the JavaScript origin instead.
4. `docker compose up -d`. No rebuild: only the hostname changed, and the browser app
   does not contain it.

## 7. Start it (bash)

    cd ~/Vaani-OJT/deploy/vultr
    docker compose up -d --build
    docker compose logs -f app

The first build takes a while: the image is about 7.8 GB on disk (2.9 GB to download, measured locally). The first start then
downloads Whisper large-v3 (about 3 GB) into the `vaani-models` volume. Later starts
skip both. Ready means these log lines:

- `whisper large-v3 on cuda/float16 loaded and warmed up in N s`
- one `piper ... loaded and warmed up` line per voice (4)
- uvicorn's `Application startup complete`

Note the seconds: they are this server's real warm-up time. Then:

    docker compose ps            # app should be "healthy"
    curl -s http://127.0.0.1:8000/health
    nvidia-smi                   # Whisper's memory use after warm-up

## 8. Smoke test

1. Open `https://203-0-113-7.sslip.io` in Chrome. It should load with a padlock, and no certificate warning.
2. Sign in, open Talk, and allow the microphone when the browser asks.
3. Do **5 turns in Hindi and 5 in English**. Wait for each reply to finish.
4. Read the time to first audio from the turn database. `end_to_first_audio_ms` is from the end of
   speech to the first reply audio sent. The date is in the container's time zone (UTC):

       docker compose exec app .venv/bin/python scripts/turn_stats.py --date $(date -u +%F)

5. Lecture: open Observe, upload one short recording with a plan, and wait for the report.
   Then use the report's print/PDF button. The PDF is made by your browser, not the server.
6. Check Whisper is on the GPU: `docker compose logs app | grep whisper` should say
   `cuda/float16`, and `nvidia-smi` should show a python process holding about 4 GB.
7. **Peak GPU memory.** This is the worst case: a live turn while a lecture is being
   transcribed, because both decode on the same GPU at once. It was never measured.
   Polling `nvidia-smi` can slow the GPU slightly, so **do not count these turns** in
   step 4's latency numbers.
   1. Open a second SSH window and start a memory log, one reading every 200 ms:

          nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -lms 200 > ~/vram.log

   2. In the browser, upload a lecture of **at least 10 minutes**, so transcription runs long
      enough to overlap. The Observe page shows it in progress, and
      `docker compose logs -f app` prints each chunk.
   3. While it is still transcribing, do **3 live turns** on Talk, in Hindi or English.
   4. When the lecture finishes, stop the log with Ctrl+C in the second window, then read the peak
      and the number of readings:

          sort -n ~/vram.log | tail -1
          wc -l < ~/vram.log

   5. Record the peak in MiB, the GPU total from `nvidia-smi`, the lecture's length and the
      date in `docs/findings/vultr-gpu/`. With the 8 GB slice, a peak within about 500 MiB
      of the total means the next long lecture could run out of GPU memory.

## 9. If the GPU misbehaves: Groq speech to text

In `deploy/vultr/.env`, set `VAANI_ASR__ENGINE=groq`, then run `docker compose up -d`.
No rebuild is needed. Speech is then transcribed on Groq's servers, so every turn's audio
leaves this server. It uses the same `VAANI_GROQ_API_KEY` and Groq's free-tier limits: 20
requests a minute, and with the per-turn language pick each turn is two requests
(`config.toml`, `[asr.groq]`). To go back, remove the line and run `docker compose up -d` again.

## 10. Update, logs, backups

Update to the latest code:

    cd ~/Vaani-OJT && git pull && cd deploy/vultr && docker compose up -d --build

Logs: `docker compose logs -f app` (the backend), `docker compose logs caddy` (HTTPS and certificates).

Daily SQLite backup at 03:15 UTC. `backup.sh` copies the database with SQLite's backup
API into `~/vaani-backups` and keeps the newest 14. Edit the schedule with `crontab -e`:

    15 3 * * * sh /home/vaani/Vaani-OJT/deploy/vultr/backup.sh >> /home/vaani/vaani-backups/backup.log 2>&1

Run it once by hand to check: `sh ~/Vaani-OJT/deploy/vultr/backup.sh`.

Copy the backups to your PC. **PowerShell**:

    mkdir $HOME\vaani-backups -Force
    scp "vaani@203.0.113.7:~/vaani-backups/vaani-*.db" $HOME\vaani-backups\

The database holds what users said. Keep the copies private.

## 11. Stop the bill

The account runs on **promotional credit only**. Vultr bills a server for every hour it
**exists**. Stopping it ("power off") does not stop the billing. Only **destroying** it does.

- **Check credit and expiry:** in the Vultr console, open **Billing**. It shows the
  remaining balance and promotional credit, and the credit's **expiry date**. Check
  it the day you deploy and every few days after.
- **Hourly price:** read it from the instance's page or the deploy page (section 1).
  Divide the remaining credit by it to see how many hours are left. Note the expiry date too.
- **Destroy before the credit runs out or expires, whichever comes first:**
  1. Copy the last backup to your PC (section 10).
  2. In the console, open the instance and choose **Destroy** (the trash icon). Confirm.
  3. Also delete any **snapshots**, **block storage** or **reserved IPs** you created. They are billed separately.
  4. In GitHub, delete the deploy key. In Google Cloud, remove the JavaScript origin.
  5. Next day, check Billing again: no instance should still be charging.
