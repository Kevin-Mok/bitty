# Benchmark window on the active desktop

An exploratory Kitty window appeared on the active desktop during benchmark development. The first attempt stopped before the compiled input probe ran. Reserve automated input for an isolated display and verify desktop latency separately.

## Evidence and impact

The exploratory launch used a fixed title and an interactive Fish prompt without a cleanup deadline. A user screenshot showed the window in use. The worker log showed a successful probe compilation. The draft used XSetInputFocus and XTestFakeKeyEvent on the inherited display. No probe keystrokes on the shared display were confirmed. The original session was left open to preserve user work. No benchmark result was accepted.

## Investigation and containment

The lookup for “XTest Xvfb input shared desktop focus benchmark” found local-tmux-edge-release-timer. Its distinction between isolated and physical results applies. Its tmux workaround does not address process ownership. The permanent fix search for “XTest Xvfb” found no applicable script.

The orchestrator interrupted the first worker, saved its partial files outside Git and required a fresh isolated retry. The first session reported interrupted and no benchmark code was committed. The retry must use unique window identities, clean up only owned sessions and reject blank or unresponsive windows. Keep normal Fish startup for release measurements.

## Verification remaining

Verify that the new runner cannot send global input on the active desktop. Exercise successful, failed and timed-out runs under a private X server. Check for leftover child processes and windows. A passing virtual display test alone cannot establish desktop latency.
