# JobPilot browser extension (development preview)

Firefox / Zen: open about:debugging#/runtime/this-firefox, choose Load Temporary Add-on, select extension/manifest.json. Temporary installs disappear on browser restart. Chrome / Chromium: open chrome://extensions, enable Developer mode, Load unpacked, choose extension/. No store publication or signing yet.

1. Open the JobPilot dashboard at http://127.0.0.1:8795 (use the existing SSH tunnel when running on a different machine). Import a resume, review and save the profile.
2. Open the extension popup on the dashboard and choose Import reviewed profile.
3. Open the actual application form on an HTTPS site. Open the popup and choose Detect application / scan fields. Review suggestions, enter missing answers in the popup, optionally remember each answer (site-only by default), select the desired fields and Fill.
4. To sync globally reusable answers back, return to the dashboard tab and choose Sync. Existing profile answers are never overwritten. Site-scoped answers stay in the extension.

Uses only activeTab, scripting, storage; no always-on website access, telemetry, or password capture. The extension reads labels and whether a control is filled, not existing values. Profile data and approved answers are stored locally in browser extension storage (not encrypted by JobPilot). Clear memory from the popup. No automatic submitting, CAPTCHA bypass, arbitrary page scripts, iframe traversal, uploads, radio groups, custom controls, or multi-step navigation. Ordinary text, textarea and native select fields are supported only when the application detector and unique labels match. Unknown questions are not sent to Ollama; answer them explicitly. This is not yet a universal application detector. Firefox/Zen and Chromium require live testing.
