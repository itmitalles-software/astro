# Orbit keyboard and screen reader notes

This is an AI-operated check for [#13](https://github.com/itmitalles-software/astro/issues/13) against `e863df3` and the accompanying website changes, 1 January 2027. Use the [local preview](website.md#local-preview-and-checks) and a fresh profile to repeat it. No installation commands need to run.

## Keyboard walk

| Try this without the mouse | Result with the change |
|---|---|
| Tab from the top and press Enter on Skip. In a second pass continue through the navigation, language and appearance controls. | Skip reaches main, then Tab reaches Install Astro. Language changes the document, heading and button labels. The toggle names the **next** language. The appearance selector follows the arrow keys. |
| Pause the cat, resume it, try Scatter, then try system reduced motion. | Pause reports pressed and offers Resume. Scatter is unavailable while paused. Reduced motion leaves a still and disables both controls. |
| From Reset, Tab twice, leaving 1 selected. Press Right, Home, End, Left, then Space. | Focus and selection move through 3, 1, 3 and 2. Previously Right stopped at 2 because it counted from the old selection. Space keeps the same button focused. Tab and Space also work without arrow keys. |
| Turn on the whole-span checkbox, split below, then Reset. Activate Right three times. Repeat with Below in German. | Reset clears the checkbox. Both split controls disable at six. Focus moves to 6 before the active control disables. Previously focus fell to the document. Shift+Tab can reach Reset. |
| Activate Copy. Hold a clipboard write pending, then resolve or reject it. Retry with Shift+Tab from selected commands. Separately, Tab twice while waiting, then reject. | Success keeps focus on Copy. Immediate denial focuses and selects the complete text for manual copying. A late refusal after moving on leaves focus and selection alone and gives instructions without claiming selection. |
| Continue past the commands, open and close all four FAQ items, follow the first item's Tab order and continue to Privacy. | The expanded answer's link is reachable. Closing it restores the shorter Tab order. No outbound links were opened. |

## Orca observations

Ubuntu 24.04.5 x86-64, Firefox 153.9.0 ESR, Orca 46.1 with English UI, isolated X11 desktop. I sent keyboard events through XTest and checked AT-SPI objects and Orca's speech requests before synthesis. These are observations from running the screen reader. Human listening, pronunciation, braille, VoiceOver and native Windows high contrast remain untested.

- Nine landmarks and eight headings in each language. Browse mode supported landmark and heading navigation. For the page's custom arrows I used sticky focus mode (Orca+A twice). In browse mode the reader can take those keys. Allow time to hear the new action after changing language.
- When the sixth pane appeared Orca requested “Pane 6 toggle button pressed.” followed by “6 panes. Pane 6 selected. Limit reached. Reset to try another layout.” The German status was “6 Panes. Pane 6 ausgewählt. Limit erreicht. Für ein neues Layout zurücksetzen.”
- Previously a successful copy gave only “Copied” and a denial only “Installation commands region selected.” With a held write I observed “Copying commands…” then “Copied” and “Installation commands copied.” An immediate denial now also gave “Clipboard access is unavailable. The commands are selected; copy them manually.” On a late denial after two Tabs, the default session link kept focus and Orca requested “Clipboard access is unavailable. Select the installation commands and copy them manually.” A real write succeeded on the isolated desktop. Waiting and refusal used a controlled clipboard stub.

## Reflow and failure checks

- Keyboard walks in Chromium at 320×600 (DE, reduced motion), 390×540 (EN, emulated forced colors) and 1280×800 (EN), and Firefox at 880×580 (DE). Checked outline styles, focus positions and sample screenshots. Firefox desktop zoom from 100% to 400% reduced the width from 1260 to 315 CSS px without page-wide horizontal scrolling. At 315×204 some controls extend beyond the viewport and require scrolling.
- From Reset, consider each current pane, Right or Below, and whole span on or off for each of three splits. This gives 12 × 16 × 20 = 3,840 sequences. At 320 px in Chromium, 1,403 sequences put at least one title box past its pane's inner edge. After the change that count was zero there, at 320 px with forced colors in German, and at 768 px in Firefox. Each pane was at least 42 × 42 CSS px. A narrow pane shows the number and keeps its full accessible name.
- With German preferred, blocking the artwork module left German content with the static cat. Blocking the main module or disabling scripting left English content marked `en`. Previously, blocking the main module could leave seven inactive controls visible. They now stay hidden. Blocking only `preferences.js` still produces a startup error and falls back to English.

These checks leave the choice of supported combinations and acceptance of #13 to the maintainers. They do not establish WCAG conformance.
