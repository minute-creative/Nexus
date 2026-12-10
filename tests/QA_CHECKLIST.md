# Nexus QA Checklist

Run before every release. Test on a real Windows machine with a loaded GGUF model.

---

## 1. App Startup

- [ ] App launches without errors
- [ ] Window appears at minimum 1050x700, resizable
- [ ] Dark theme renders correctly (zinc palette, no white flashes)
- [ ] Menu bar shows: File, Edit, Branch, Project
- [ ] Status bar shows "No model loaded" or model name
- [ ] Sidebar icon rail renders with all buttons
- [ ] Welcome screen appears in chat area with 4 suggestion cards
- [ ] No console errors or unhandled exceptions in stdout

## 2. Model Loading

- [ ] Settings > Model > Browse finds .gguf files
- [ ] Load Model button loads model, status shows "Loaded"
- [ ] Status bar updates with model name
- [ ] Model/effort picker button shows model name
- [ ] Quick-switch combo in status bar lists available models
- [ ] Switching model via combo unloads old, loads new
- [ ] Switching model via picker popover works identically
- [ ] Unload button clears model and status
- [ ] Loading invalid file shows error dialog, doesn't crash
- [ ] Loading while already loaded cleanly replaces model

## 3. Hardware Auto-Tune

- [ ] Settings > Hardware > "Rescan Hardware" shows CPU, GPU, RAM info
- [ ] CPU name, vendor, core count are correct
- [ ] AVX/AVX2 flags match actual CPU capabilities
- [ ] GPU list shows all installed GPUs with correct VRAM
- [ ] NVIDIA GPUs show CUDA available (if nvidia-smi present)
- [ ] "Auto-Configure Everything" sets threads, context, batch, GPU layers
- [ ] Auto-configured values appear in Model tab spinners
- [ ] On hybrid Intel CPU (12th+): threads = P-core count only
- [ ] On non-hybrid CPU: threads = physical cores - 1
- [ ] GPU layers don't exceed model's block_count
- [ ] Context size is within model's trained limit
- [ ] Backend selector correctly recommends CUDA > Vulkan > CPU
- [ ] Disabling auto-detect checkboxes enables manual spinners
- [ ] Manual overrides are preserved across app restarts

## 4. Chat — Basic Flow

- [ ] Welcome screen hides after first message
- [ ] Typing text and pressing Enter sends message
- [ ] User bubble appears with "You" label and correct text
- [ ] Assistant bubble appears with "Nexus" label
- [ ] Tokens stream in real-time (not all-at-once)
- [ ] Stop button appears during generation
- [ ] Stop button stops generation mid-stream
- [ ] Send button reappears after generation completes
- [ ] Shift+Enter inserts newline instead of sending
- [ ] Context % updates after each message exchange
- [ ] Context % color changes: green < 70% < yellow < 85% < red

## 5. Chat — Model/Effort Picker

- [ ] Clicking picker button opens popover above input
- [ ] Popover shows "Model" section with available models
- [ ] Current model has checkmark
- [ ] Clicking different model switches it
- [ ] Popover shows "Effort" section with Low/Medium/High/Max
- [ ] High is marked "(Recommended)"
- [ ] Current effort has checkmark
- [ ] Switching effort updates picker button label
- [ ] Different effort levels produce noticeably different response styles
- [ ] Popover closes on outside click
- [ ] Popover closes after selection

## 6. Chat — Thinking Mode

- [ ] Low effort: fast response, no thinking tokens
- [ ] Medium effort: shorter thinking in `<think>` tags
- [ ] High effort: longer thinking, better quality
- [ ] Max effort: deepest reasoning
- [ ] "Show thinking" toggle appears when thinking tokens present
- [ ] Clicking toggle shows/hides thinking content
- [ ] Thinking content is italicized and styled differently
- [ ] Qwen3 models: `/think` or `/no_think` tags injected correctly

## 7. Chat — Edit & Regenerate

- [ ] User message shows "Edit" button on hover/always
- [ ] Clicking Edit: messages after that point are removed
- [ ] Edit text loads back into input field
- [ ] Submitting edited text re-runs conversation from that point
- [ ] Assistant message shows "Retry" button
- [ ] Clicking Retry: removes that response, regenerates
- [ ] Regenerated response may differ from original
- [ ] "Copy" button copies assistant message to clipboard

## 8. Chat — Attachments & Voice

- [ ] 📎 button opens file picker for images
- [ ] Dragging image onto input shows attachment bar
- [ ] Attached image shows in user bubble
- [ ] Image is encoded as base64 in multimodal message
- [ ] ✕ button clears attachment before sending
- [ ] Dragging audio file (.wav/.mp3/.m4a) starts transcription
- [ ] Transcription progress bar appears during processing
- [ ] Transcribed text inserts into input field
- [ ] 🎙 button toggles recording (if sounddevice installed)
- [ ] Recording indicator shows while active
- [ ] Stopping recording triggers transcription

## 9. Conversations

- [ ] Ctrl+N creates new chat
- [ ] New chat appears in sidebar list
- [ ] Clicking sidebar item switches conversation
- [ ] Previous conversation is preserved when switching back
- [ ] Delete conversation removes from sidebar
- [ ] Ctrl+W deletes current conversation
- [ ] First message auto-generates conversation title
- [ ] Title shows in sidebar and chat top bar
- [ ] Conversations persist across app restarts
- [ ] Search bar in sidebar filters conversations by title

## 10. Branching

- [ ] Ctrl+B or Branch > New Branch creates branch
- [ ] Branch label appears in top bar (e.g., "⎇ experiment")
- [ ] Branch tree in sidebar shows all branches
- [ ] Switching branch loads that branch's messages
- [ ] Each branch has independent message history
- [ ] Merging branch summarizes and appends to target
- [ ] Deleting branch removes it and switches to main
- [ ] Cannot delete main branch

## 11. Projects

- [ ] Project > New Project creates named project
- [ ] Project appears in sidebar project list
- [ ] Double-clicking project opens project panel
- [ ] Project panel shows instructions, skills, files fields
- [ ] "Add Chat to Project" assigns conversation
- [ ] Filtering by project shows only its conversations
- [ ] Project system prompt is applied to new chats in project
- [ ] Project panel closes with close button

## 12. Context Compression

- [ ] Long conversations trigger compression at ~70% context
- [ ] Compression bar appears: "Context compressed to save space"
- [ ] Compressed conversation still generates coherent responses
- [ ] Compression keeps last 6 messages + summary of earlier ones
- [ ] KV cache info shows in Settings > Hardware
- [ ] "Clear Cache" button works and updates disk usage

## 13. System Prompt

- [ ] ⚙ Sys button opens system prompt dialog
- [ ] Default system prompt from Settings is pre-populated
- [ ] Custom system prompt saves per-conversation
- [ ] Clearing system prompt removes it
- [ ] System prompt affects model behavior

## 14. Import / Export

- [ ] Ctrl+E exports current conversation as .md
- [ ] Exported markdown has correct role labels (You/Nexus)
- [ ] File > Import loads ChatGPT JSON exports
- [ ] File > Import loads Markdown conversations
- [ ] Imported conversations appear in sidebar

## 15. MCP Servers

- [ ] Settings > MCP shows server list
- [ ] Add Server opens editor dialog
- [ ] Preset dropdown fills in known servers (GitHub, Figma, etc.)
- [ ] Transport toggle between stdio/sse enables correct fields
- [ ] Connect button attempts connection
- [ ] Connected servers show in chat status bar
- [ ] Disconnect button cleanly disconnects
- [ ] Remove button deletes server from list

## 16. API Server

- [ ] Settings > API Server shows enable toggle and port
- [ ] Enabling starts server on configured port
- [ ] `curl localhost:1234/v1/models` returns model info
- [ ] Chat completions endpoint works
- [ ] API key authentication works when configured
- [ ] Disabling stops the server

## 17. Appearance

- [ ] Preset accent colors change immediately
- [ ] Custom color picker works
- [ ] Font size slider adjusts interface text
- [ ] Accent color persists across restarts
- [ ] Default system prompt saves from Appearance tab

## 18. Auto-Updater

- [ ] Update check runs on startup (or sidebar shows update available)
- [ ] Update button initiates download with progress
- [ ] Download completion shows "Restart to Apply"
- [ ] Restart button saves conversations and triggers update

## 19. Browser Tool

- [ ] 🌐 button opens browser window
- [ ] Browser loads web pages
- [ ] Snapshot-to-chat inserts page content into input

## 20. Keyboard Shortcuts

- [ ] Ctrl+N: New chat
- [ ] Ctrl+W: Close current chat
- [ ] Ctrl+E: Export conversation
- [ ] Ctrl+F: Focus search in sidebar
- [ ] Ctrl+B: Create branch
- [ ] Ctrl+P: Prompt library
- [ ] Ctrl+,: Open settings
- [ ] Ctrl+D: Open download dialog

## 21. Edge Cases & Stress

- [ ] Empty message (no text, no image) is not sent
- [ ] Very long message (10,000+ chars) sends and renders
- [ ] Rapid send/stop/send doesn't crash
- [ ] Switching conversations during generation doesn't corrupt state
- [ ] Loading very large model (~30GB) doesn't OOM (mmap should handle)
- [ ] Multiple conversations open doesn't leak memory
- [ ] App handles no internet gracefully (update check, model download)
- [ ] App handles missing model file on startup
- [ ] Settings file corruption doesn't crash (defaults apply)

## 22. Performance

- [ ] Token streaming is smooth (no jank during long responses)
- [ ] UI stays responsive during model loading
- [ ] Hardware scan doesn't freeze the UI
- [ ] Scrolling through long conversations is smooth
- [ ] No visible lag when switching between conversations
- [ ] Memory usage stays stable during extended use
