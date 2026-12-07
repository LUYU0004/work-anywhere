# Online snapshot for shared development

Branch: `admin-web-login`. Captured from the live cloud installation on 2026-12-07.

`services/api/app.py`, `apps/mobile/index.html`, login modules and referenced meeting modules/assets are the live versions. `deploy/996.nginx` is copied from `/etc/nginx/sites-available/voiceide-996`; the publisher template was verified identical before export. Preserve this configuration when publishing so browser login is not replaced by the previous Basic-auth configuration.

This branch is a synchronization baseline, not a merge or deployment. Jonty should merge feature changes into this baseline, retaining the existing layout, themes, quota indicator and login flow. No production application files were modified during this synchronization.

No htpasswd, workspace registry, session database, private keys, API keys or runtime data are included. Source literals were scanned for credential patterns and authentication configuration reviewed. Certificate/key file paths in Nginx are references only.

API service user: `voiceide`. Write access to `/var/lib/voiceide/` verified. Judge configuration must remain outside Git at `/etc/voiceide-judge.json`, owner `voiceide`, mode `0600`. The config was created from the separately supplied private key file, with owner `voiceide` and mode `0600`; service-account readability was verified. No key or placeholder is included in this branch. Intended endpoint is `https://api.hop-base.com/`, model `jev-1.14.0`.
