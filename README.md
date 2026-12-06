# Favorites UI evidence

Captured from the real application on 2026-12-07.

- Viewport: 1280x900, device scale factor 1, light color scheme, headless Chromium.
- Baseline revision: `2a2c51c99b23ebe95a12bc05f93c46cf7483e337` (origin/main), served at `http://127.0.0.1:5001`.
- Changed revision: ticket branch `agent/post-favorites-4f549b61f18b` based on `2a2c51c99b23ebe95a12bc05f93c46cf7483e337`, served at `http://127.0.0.1:5002`.
- User: `alice`; same seeded posts on both revisions.
- `before-index.png`: baseline home page. No favorite controls and no Favorites nav link.
- `after-index.png`: changed home page before favoriting. Favorite button per post and Favorites nav link.
- `after-index-favorited.png`: changed home page after favoriting post 1. The control now reads Unfavorite.
- `after-favorites.png`: changed `/favorites` page after favoriting post 1. Only Alice's favorite is listed, rendered through `_post.html` with `span#post1`.
- The baseline has no `/favorites` route, so there is no baseline capture of that page; the baseline home page demonstrates the missing entry point.

Capture harness note: `www.gravatar.com` is unreachable from this sandbox, so the harness fulfilled the existing Gravatar avatar URLs with local neutral initial placeholders. Application HTML, CSS, routes, templates and behavior are otherwise the actual revisions. Bootstrap and moment.js assets were served from local copies of the exact CDN files to avoid network stalls.
