/**
 * GoogleButton -- Google's own "Sign in with Google" button.
 *
 * Google Identity Services (GIS) is a script Google hosts. Once loaded it
 * puts `window.google.accounts.id` on the page. We tell it our client ID and
 * a callback (initialize), then ask it to draw its button into our <div>
 * (renderButton). Google draws the button inside its own frame, so we cannot
 * restyle it: we choose only Google's presets (pill shape; the outline theme
 * on the light page, filled_black on the dark one). The page's ink toggle
 * redraws it in the other preset.
 *
 * The box it draws into has `color-scheme: light` (login.css, .lg-gsi), on
 * this element only. Google's frame is a page from another site; when our
 * page is dark and that frame's page is light, Chrome paints the frame on an
 * opaque white backdrop, the "white box". Saying "light" here makes the two
 * agree, so the frame stays see-through. See docs/learning/frontend-learning/29-review-fixes.md.
 *
 * When the user picks an account, Google calls our callback with an ID token
 * (a JWT signed by Google) in `response.credential`; the page sends that to
 * our backend. We never see a password, and the browser never needs a secret.
 *
 * The script is added once per page load with a plain <script> tag (no npm
 * package). The promise below is module-level so a second mount reuses it.
 */

import { useEffect, useRef, useState } from 'react';
import { GIS_SCRIPT_URL, GOOGLE_CLIENT_ID } from '../config.js';
import { TEXT } from './loginContent.js';

let gisPromise = null;

function loadGis() {
  if (!gisPromise) {
    gisPromise = new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = GIS_SCRIPT_URL;
      script.async = true;
      script.onload = () => resolve(window.google.accounts.id);
      script.onerror = () => {
        gisPromise = null; // let a later mount try again
        reject(new Error('GIS failed to load'));
      };
      document.head.appendChild(script);
    });
  }
  return gisPromise;
}

// Google accepts a button width from 200 to 400 px.
const clampWidth = (px) => Math.max(200, Math.min(400, Math.round(px)));

export default function GoogleButton({ onCredential, ink }) {
  const boxRef = useRef(null);
  const [failed, setFailed] = useState(false);
  // GIS once it has loaded and been given our client ID; null before.
  const [gis, setGis] = useState(null);
  // The latest callback, read when Google calls back. GIS keeps the function
  // it was given at initialize; reading through a ref means it never calls a
  // stale one after the page re-renders.
  const onCredentialRef = useRef(onCredential);
  useEffect(() => { onCredentialRef.current = onCredential; });

  // 1. Load GIS and initialize it, once per mount.
  useEffect(() => {
    if (!GOOGLE_CLIENT_ID) return undefined;
    let alive = true; // false after unmount: do not touch a removed node
    loadGis().then((loaded) => {
      if (!alive) return;
      loaded.initialize({
        client_id: GOOGLE_CLIENT_ID,
        callback: (response) => onCredentialRef.current(response.credential),
      });
      setGis(loaded);
    }).catch(() => { if (alive) setFailed(true); });
    return () => { alive = false; };
  }, []);

  // 2. Draw the button, and draw it again when the page's theme flips.
  // renderButton puts a new frame into the box; emptying it first means the
  // old frame never sits next to the new one.
  useEffect(() => {
    if (!gis || !boxRef.current) return;
    boxRef.current.replaceChildren();
    gis.renderButton(boxRef.current, {
      theme: ink ? 'filled_black' : 'outline', shape: 'pill', size: 'large', text: 'signin_with',
      width: clampWidth(boxRef.current.clientWidth),
    });
  }, [gis, ink]);

  if (!GOOGLE_CLIENT_ID) return <p className="lg-note" role="alert">{TEXT.noClientId}</p>;
  if (failed) return <p className="lg-note" role="alert">{TEXT.googleFailed}</p>;
  return <div ref={boxRef} className="lg-gsi" />;
}
