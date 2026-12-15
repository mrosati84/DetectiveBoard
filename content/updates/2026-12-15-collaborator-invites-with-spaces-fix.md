---
title: Fix for inviting collaborators with spaces in their username
date: 2026-12-15
summary: Collaborator invites now keep usernames containing spaces intact instead of splitting them, and new registrations disallow spaces and commas.
tag: Fix
notify: true
draft: false
---

We've fixed a bug in the **Collaborate** modal where inviting an existing DetectiveBoard user whose username contains a space (such as `roni iron`) would split the username into two separate entries and fail to find the account.

## What changed

- **Spaces preserved in collaborator invites**: typing or pasting a username with spaces in the **Collaborate** modal now keeps it as a single username chip. You can still invite multiple collaborators at once by separating usernames with commas or newlines.
- **Cleaner usernames for new accounts**: new registrations no longer allow spaces or commas in usernames (in addition to `@`), preventing ambiguity when sharing boards with collaborators.
- **Existing accounts unaffected**: if your existing account already contains spaces in its username, you can continue logging in normally and be invited to collaborate on any board.

---

Thanks for reporting this issue! If you run into anything else, click **Feedback** in the board header to let us know.
