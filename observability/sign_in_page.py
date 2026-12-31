from __future__ import annotations

_SIGN_IN_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Conclave · Agent Plinko Observatory</title>
<style>
  *{box-sizing:border-box}
  body{font:15px -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:#080a0f;color:#f1f4fa;
       display:flex;align-items:center;justify-content:center;min-height:100dvh;margin:0;padding:18px}
  form{background:#111520;border:1px solid rgba(255,255,255,.1);border-radius:14px;padding:24px;width:100%;max-width:340px;
       box-shadow:0 16px 40px rgba(0,0,0,.45)}
  h1{font-size:17px;margin:0 0 6px;letter-spacing:-.02em}
  p{font-size:13px;color:#8f9bb3;margin:0 0 18px;line-height:1.45}
  input{width:100%;padding:11px 12px;border-radius:9px;border:1px solid rgba(255,255,255,.15);
        background:#080a0f;color:#f1f4fa;margin-bottom:12px;font-size:16px;-webkit-appearance:none}
  input:focus{outline:none;border-color:#6e95ff;box-shadow:0 0 0 3px rgba(79,124,255,.22)}
  button{width:100%;padding:11px 14px;border-radius:9px;border:0;background:#4f7cff;color:#fff;
         font-weight:600;cursor:pointer;font-size:15px}
</style></head>
<body><form method="post" action="/sign-in">
  <h1>Conclave · Agent Plinko</h1>
  <p>Enter <code>CONCLAVE_OBS_TOKEN</code> to view live trajectories.</p>
  <input type="password" name="token" placeholder="Access token" autocomplete="current-password" autofocus required>
  <button type="submit">Open Observatory</button>
</form></body></html>"""
