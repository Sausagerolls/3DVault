# 3DVault for Home Assistant

Brings the printers from a 3DVault server into Home Assistant, with a dashboard card.

## Install

1. In HACS, open the menu, choose **Custom repositories**, and add
   `https://github.com/Sausagerolls/3DVault` as an **Integration**.
2. Install **3DVault** and restart Home Assistant.
3. 3DVault servers on the same network are found by themselves, wherever they run (a NAS,
   Docker, or the Home Assistant add-on): open **Settings > Devices & services** and set up the
   discovered 3DVault. A server on another network, or one with discovery turned off, can be
   added with **Add integration > 3DVault** and its address, such as `http://192.168.1.20:8000`.
4. Sign in with a 3DVault account. The password is only used once, to get a token for Home
   Assistant, and isn't stored. The token is listed under Settings > Account in 3DVault, where
   it can be revoked.

## What you get

Each printer becomes a device with:

- **Sensors:** state, progress, time remaining, finish time, layer, nozzle and bed temperature,
  current print, its filament and cost, prints waiting and queue time, loaded spool, and grams
  and percent left on the spool.
- **Binary sensors:** online, bed needs clearing, problem.
- **Buttons:** pause, resume, stop, bed cleared.
- **Switch:** power off after print, for printers with a power switch attached in 3DVault. Turn
  it on during a print and 3DVault turns the printer off when the print ends and the nozzle has
  cooled, even with prints waiting in the queue. It turns itself off once the printer is off.
- **Light:** the printer's own light, for printers that report one (Bambu Lab printers'
  chamber light).
- **Select:** the loaded spool, from 3DVault's spool library.
- **Cameras:** the printer's camera and any network cameras attached to it in 3DVault. 3DVault
  shares one connection to each camera, so watching in Home Assistant doesn't take the stream
  from the 3DVault apps.

## Dashboard card

The integration adds the card to every dashboard. Add a card, search for **3DVault printer**,
and choose the printer. Or in YAML:

```yaml
type: custom:vault3d-card
device_id: <the printer's device id>
show_camera: true
```

The card shows the live camera, progress, time left and finish time, temperatures, cost, the
spool with a picker to change it, the controls that apply now (pause, resume, stop, bed
cleared, power off after print), and the Home Assistant switches attached to the printer in
3DVault. Pause, stop, power off after print, and turning a power switch off ask first.

## Automation ideas

- Notify when **State** changes to `finished` or `failed`.
- Warn when **Spool remaining** drops below 50 g.
- Turn on a light when **Bed needs clearing** turns on.
