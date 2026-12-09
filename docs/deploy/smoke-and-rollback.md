# Deploying dev with schema v10: before, smoke test, rollback

For the Vultr server (CPU or GPU compose file; runbooks `vultr-cpu.md`, `vultr-gpu.md`).
This deploy is the first one with: uvicorn `--factory` in both Dockerfiles (PR #98),
database schema v10 (PR #96, the interview tables), the interview API and the talk
pipeline changes in `turns.py`, `gateway.py`, `protocol.py` and `asr/` (PR #98). The
interview page itself is hidden on dev (no nav link, `/interview` is not found).

**Schema v10 is one-way.** At its first start the new code migrates `data/vaani.db` from
v9 to v10. Older code then refuses to start on that file: `db.py` raises `DbOpenError`
("schema version 10, this code knows 0 to 9") and the container restarts in a loop. So a
rollback is the old commit AND the database backup made just before the deploy.

## 1. Before pulling (bash, on the server)

    cd ~/Vaani-OJT
    git rev-parse --short HEAD | tee ~/vaani-predeploy-commit.txt   # the rollback commit
    sh deploy/vultr/backup.sh                                       # prints the backup's file name
    cd deploy/vultr
    docker compose exec -T app .venv/bin/python -c "import sqlite3; print(sqlite3.connect('file:data/vaani.db?mode=ro', uri=True).execute('PRAGMA user_version').fetchone()[0])"

The last line prints the schema version now on the server (9 expected). Write down the
backup's file name (`~/vaani-backups/vaani-<stamp>.db`): it is the one to restore.

## 2. Deploy

    cd ~/Vaani-OJT && git pull && cd deploy/vultr && docker compose up -d --build
    docker compose logs -f app

Ready means: `database ... open (WAL, schema v10)`, the voice lines, `Application startup
complete`. Then:

    docker compose ps                                                     # app "healthy"
    curl -s http://127.0.0.1:8000/health                                  # {"status":"ok",...}
    curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/auth/me   # 401: answers, signed out
    docker inspect --format '{{json .Config.Cmd}}' "$(docker compose images -q app)"   # has create_app --factory

## 3. Smoke checklist (browser, signed in)

- [ ] The site loads over HTTPS; sign in works.
- [ ] **Talk:** one turn in Hindi and one in English, each reply heard to the end. (This also
      proves the WebSocket: `session.start` needs the sign-in cookie.)
- [ ] **Observe:** upload one short recording with a plan; wait for "processing" to become the
      finished report (`docker compose logs -f app` shows the chunks and the analysis).
- [ ] **Both PDFs** on that report: "Download study notes (PDF)" (title, date, topics, study
      notes, interview questions with their outlines) and "Download educator review (PDF)"
      (expectations, timing, minutes per topic, pauses, delivery, class summary, feedback,
      evidence check). Each opens its print view; save it as PDF and check its sections are
      there and none of the other's. A part that failed prints "Not available for this
      lecture.", never an error message. The same two buttons are on the lecture opened from
      History (`/history?lecture=...`). "Download (Markdown)" still downloads.
- [ ] **Gemini log line:** `docker compose logs app | grep "gemini call"` shows one line per
      analysis request with its finish reason and token counts (STOP expected; never the
      reply's text).
- [ ] **History:** two tabs, Conversations and Lectures; the new turn and lecture are listed.
- [ ] `/interview` shows the not-found page; no nav shows an Interview item.
- [ ] `docker compose logs app | grep -iE "error|traceback"` shows nothing new.

## 4. Rollback

Only if the smoke test fails in a way a fix cannot wait for. Everything written after the
backup of step 1 (conversations, lectures, reports) is lost.

The commit to go back to is the one in `~/vaani-predeploy-commit.txt`. If it was not
recorded: dev's last commit before schema v10 is `2c6c98b` (PR #95); every dev commit
from `fd20c50` (PR #96) on has v10.

    cd ~/Vaani-OJT/deploy/vultr
    docker compose stop app
    docker volume ls | grep vaani-data            # the volume's name, e.g. vultr_vaani-data
    docker compose run --rm --no-deps --entrypoint id app   # the image user's uid (1000 expected)
    # Put the backup back, and delete the WAL files: a v10 -wal file replayed onto the
    # restored v9 file would corrupt it. Use the volume name, uid and backup name from above.
    docker run --rm -v vultr_vaani-data:/data -v "$HOME/vaani-backups":/b alpine \
      sh -c 'cp /b/vaani-<stamp>.db /data/vaani.db && rm -f /data/vaani.db-wal /data/vaani.db-shm && chown 1000:1000 /data/vaani.db'
    cd ~/Vaani-OJT && git checkout "$(cat ~/vaani-predeploy-commit.txt)"
    cd deploy/vultr && docker compose up -d --build
    docker compose logs -f app                    # must say "schema v9", no DbOpenError

`git checkout` leaves the repository on a detached commit; `git checkout dev` returns to
the branch when the fix is merged. Before deploying again, run step 1 again.
