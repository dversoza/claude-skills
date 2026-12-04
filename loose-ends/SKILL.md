---
name: loose-ends
description: Audit the current session for unfinished work before it closes. Use at the end of a session or a task. Triggers on "anything left?", "did we miss something?", "are we done?", "can I close this session?", "wrapping up", and "what needs a ticket or a new session?". Do not use for a status question in the middle of a task. Read-only - it reports and does not fix.
---

# Loose Ends

Audit this session and report what is still open. Do not fix anything during the audit.

## Rules

- Answer from evidence, not from memory. Reread the conversation and run the checks. Report each as "checked X, found Y".
- If a check was not run, say so. Do not call a repository clean if you did not inspect it.
- Do not invent items. If nothing is open, say that in one line and stop.
- Do not commit, push, create tickets, or start sessions. Propose them and wait.

## Checks

1. Requests. List every request the user made in this session, including requests made in passing or changed later. Mark each one done, partial, not started, or dropped. Give the reason for each dropped request.
2. Verification. List each claim that something works, passes, or is fixed. Mark whether a command or an observation in this session proved it. A report from a sub-agent or a side session is a claim, not a proof. Check it against the diff. If one cheap read-only command can prove a claim, run that command now.
3. Working state. For each repository this session touched, run `git status --short` and `git log --oneline HEAD --not --remotes` now. Do not trust earlier output. Mark changes that this session did not make as pre-existing. If the branch has a PR, run `gh pr view --json state,mergeable,reviewDecision` and `gh pr checks`. Also list background commands, sub-agents, side sessions, scheduled tasks, and worktrees that this session started and that still run or exist.
4. Temporary state. List changes made to get unblocked that must be reverted: debug logging, skipped or disabled tests, bypassed hooks, toggled flags or settings, test data, port-forwards, and temporary files.
5. Deferred work. Reread the conversation for work that was set aside, skipped, or replaced by a workaround. Judge by meaning. A keyword match alone is not an item. Search the changes this session made for added `TODO`, `FIXME`, and `HACK` markers.
6. Unsaved work. List results that exist only in this conversation and that the user will need later: a plan, an analysis, a draft, a decision and its reason.
7. Open questions. List questions to the user that have no answer. List decisions made on an assumption that the user did not confirm.
8. Other people. List anything that waits on a person, a review, a deploy, or a date.

## Report

Start with one line: done, in progress, or blocked, with the count of open items. Then group the open items by where they belong. List each item once. Omit empty groups.

- Finish here: small work that needs this session's context.
- New session: self-contained work. Give a brief that the user can paste: the goal, the files, what done looks like, and the approaches that already failed.
- Ticket: work for a later date or for another person. Give a title and one sentence. Use the tracker the project already uses.
- Waiting on you: a decision, an approval, or an action that only the user can take.
- Waiting on others: who, and for what. Say so if the owner is not clear.

Give each item one line with its evidence: a file, a command result, or the message that raised it. End with the one action you recommend next.
