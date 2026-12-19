# AnyHelp phone acceptance checks

Use [AnyHelp](https://anyhelp-eight.vercel.app/) in Android Chrome on mobile data. Leave Ammu awake and online. Use the Google account that owns Ammu. No USB or VPN is needed. Use only sandbox folders and disposable conversations.

1. Turn off Wi-Fi. Open the site and sign in. In Environments, open Ammu. Expect Online and the existing threads. Do not unpair Ammu. Install using Chrome's home screen menu and reopen.
2. Tap New thread. Leave No project selected. Choose Codex and send â€œReply only READY. Do not use tools.â€ Reject it first. Expect no agent execution. Repeat in a new thread and approve.
3. Tap New project and enter a unique name such as PhoneCheck01. Choose Codex and ask â€œReturn the current directory. Do not change any files.â€ Approve. The last folder should match the new name. Repeat in test2 and expect C:\sandbox\test2.
4. In one thread send â€œRemember LIME-712 only for this conversation. Do not save files.â€ Close Chrome, reopen the thread, and ask for the word. Expect LIME-712. Start a different thread and verify it has separate history.
5. In the new disposable project approve â€œCreate only phone-check.txt with the text AnyHelp OK.â€ Verify the file on the laptop under the user's AnyHelp workspace. Review the prompt before approving.
6. Request a long explanation without tools. Queue another prompt, switch networks, close the PWA and reopen. Check for one copy of each prompt. Approve or reject the queued follow-up. Repeat with Stop agent and check for cancelled status. Cancellation does not undo writes.
7. Check two threads, search, pin, rename and archive. Compare with the same account on desktop. Import a disposable native session through Thread options â†’ Import existing session using its original provider, project and native ID. Verify context with a follow-up. Check recent visible messages. Import reads at most 300 entries and 120,000 characters from supported local indexes. The provider retains the original session.
8. With no work running, restart Windows and sign in. Open no terminals. Check Ammu reconnects and the same project and history remain. Repeat with the laptop locked but awake.
9. Test expiry, reuse and unpairing only with a separate disposable registration. Revocation should disconnect it and block its saved credential. Never share pairing codes or tokens.

If remote access fails, check the backend health endpoint by appending `/health` to your configured API URL. An ngrok browser notice may appear. Expect a JSON status of ok. Check the AnyHelp Host task and local logs in .anyhelp-run. Ask every time reviews the prompt. Codex Smart and OpenCode/Kilo Review tools can also forward provider permission requests. No active adapter advertises live pause.


## Module 2 combined acceptance pass

Use a disposable project and avoid private attachments. Provider requests may consume quota.

1. In a Codex Smart thread, attach a small PNG or JPEG under 510 KB with the plus button. Ask for the main colour. Attach a small UTF-8 text file under 24 KB and check its contents appear in the composer before sending.
2. Ask for a long explanation. While running, type a correction and use Steer current turn. Verify the correction appears in the current turn. The regular send button queues a separate turn.
3. Open Activity and check the Codex limits, token count and duration. Missing provider data must remain unknown.
4. Choose OpenCode and Review tools in a disposable thread. Ask it to run only echo GREEN. Reject the command. Check the decision survives reopening. Repeat with Kilo if available.
5. Ask one provider to remember a unique word. Switch agents in the same thread, approve the transfer of recent context and ask for the word. New threads stay separate.
6. Open a thread on a desktop wider than 960 pixels. Check the left project rail, search, switching and new thread creation. Compare the same thread on mobile.
7. Use a disposable external session for import. Confirm that a session from another project cannot be attached by pasting its ID. Check that the same ID cannot be imported twice.

## Native Kilo acceptance

Choose Kilo Code, Kilo Auto (free), and Review tools. Use a sandbox thread. Ask for only the command echo GREEN. Reject it once. In the next turn request it again and approve only if the command matches. The decision must appear once in history. Ask the agent to remember a new random word, reopen the same thread, and ask for the word. The separate Kilo Gateway option has no shell.

Queue a second message during a long task. Tap Pause queue after current task. The current task should finish and the second should remain queued. Tap Resume queued prompts and verify that the second starts exactly once. A cancelled task, a failed task or an agent restart leaves queued work paused until resumed.
