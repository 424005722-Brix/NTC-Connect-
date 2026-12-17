# NTC: Connect

NTC: Connect is a Django-based community app for National Teachers College students. It helps students find interest groups, participate in group discussions, and coordinate activities.

## Core features

- Student registration and login with a nine-digit `@ntc.edu.ph` email. New accounts remain inactive until NTC staff manually verify enrollment in the school records.
- Group discovery by keyword, category, membership count, and recency.
- Every new group is held for administrator approval. New categories have their own approval status and must be approved before the associated group can be approved.
- Group creation supports an optional cover image (up to 5 MB). Images are stored under Django's configured media directory.
- Group owners choose public or private visibility. Public group content is readable by other signed-in students; private groups hide their description, posts, events, and member list from nonmembers.
- Open groups or groups that require moderator approval for new members.
- Owners and moderators have a separate group settings page after administrator approval. A saved settings or cover change starts a shared 14-day cooldown; the first change after approval is available immediately.
- Group owners can appoint moderators; owners and moderators can manage join requests, set visibility and join policies, pin approved posts, and organize events.
- Member posts require Django admin approval and can include up to four JPEG, PNG, WebP, MP4, or WebM attachments (20 MB each), with local previews before submission. Post media is stored privately and served only to authorized group viewers.
- Members can add emojis to posts, comments, and replies; react to posts, comments, or replies using the accessible hover/click reaction picker; reply one level deep to comments; and report posts or comments.
- Posting, commenting, replying, and reacting update the feed asynchronously without a full-page reload.
- Group events support member RSVPs.
- In-app notifications cover post moderation, comments, reactions, membership requests, moderator roles, and event activity.

The app validates the email format but does not connect to NTC's student database. Enrollment verification is a manual staff workflow until an authorized school integration is available.

## Run locally

From the project root in PowerShell:

```powershell
cd backend
..\.venv\Scripts\python.exe manage.py migrate
..\.venv\Scripts\python.exe manage.py runserver
```

Run the core tests with:

```powershell
..\.venv\Scripts\python.exe manage.py test core
```