/* Where to get the 3DVault apps, shown under Settings > Account.
   When an app goes live somewhere new, put its link in `url`; until then it shows "Coming soon". */

import { BASE } from "./api";

/** `download`: a file served by this server rather than a page to open. */
export type AppLink = { name: string; detail: string; url: string | null; action: string; download?: boolean };

export const APP_LINKS: AppLink[] = [
  {
    name: "Android",
    detail: "Download the APK from the latest GitHub release. The app updates itself after that.",
    url: "https://github.com/Sausagerolls/3DVault/releases/latest",
    action: "Latest release",
  },
  {
    name: "iPhone and iPad",
    detail: "On the App Store once Apple has approved it.",
    // App Store record 6825552886: https://apps.apple.com/app/id6825552886
    url: null,
    action: "App Store",
  },
  {
    name: "Mac",
    detail: "On the Mac App Store once Apple has approved it.",
    url: null,
    action: "Mac App Store",
  },
  {
    name: "OrcaSlicer plugin",
    detail:
      "For OrcaSlicer 2.5 or later: shows 3DVault in a tab, opens files on the plate, checks a slice's filament against your spools and shares presets. In OrcaSlicer choose Plugins > Install Local Plugin, then enter this server's address and a print host API key in the plugin's settings.",
    url: `${BASE}/orca-plugin`,
    action: "Download",
    download: true,
  },
];
