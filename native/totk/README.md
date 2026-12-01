# Tears of the Kingdom on Mac

Open **Longshot** in Applications. If you have installed both games, choose **Ocarina of Time** or **Tears of the Kingdom**. If you have installed one game, Longshot opens it directly. Each title keeps its own saves.

The TotK installer supports the base game with the 1.4.3 update on Apple silicon. It uses TotK Recomp to read the executable and translate cheat definitions. MacNativeGames runs the game on ARM64 and renders it with Metal. The installer downloads pinned versions of both projects. [TotK Recomp](https://github.com/valentderah/totk-pc-recomp) · [MacNativeGames](https://github.com/ly05010419/MacNativeGames)

In the Mac release installer, choose **Tears of the Kingdom** and select your base game, 1.4.3 update and `prod.keys` when prompted. Install Python 3.14 or later before running the installer. To build directly from the repository instead, run the command below with the paths to your local files. The first build prepares the shaders for Metal. It adds the picker to Longshot and stores the TotK engine in Application Support. The game files, input keys, equipment names, and generated code stay on your Mac.

```sh
python3.14 native/totk/install.py "/path/to/base.xci" "/path/to/update.nsp" "/path/to/prod.keys"
```

| Action | Default control |
| --- | --- |
| Move | W, A, S, D |
| Jump | Space |
| Attack | F or left click |
| Target or shield | Hold 1 or right click |
| Ability (L) / throw (R) | Q / P |
| Bow (ZR) | Hold minus, or click the mouse wheel to toggle |
| D-pad | Arrow keys |
| Talk or confirm | E or Return |
| Sprint or cancel | Shift or Backspace |
| Open settings | F1 or Command-comma |
| Open World Maps | M or View → World Maps |
| Open the Purah Pad after receiving it | Tab |
| Open cheats | Keypad 5 or the Longshot Cheats menu item |
| Release the mouse | Option-§ |
| Capture the mouse again | Click the game or press Option-§ again |

Open the **View** menu to select a frame limit. The game uses elapsed time for its simulation. A frame limit sets the maximum rate. The actual frame rate depends on the scene and the display.

Press **keypad 5** to open 19 cheat switches. All switches start off. Multi-jump gives Link one more jump each time you press Jump in the air. Full wallet returns 999,999 rupees when the game reads the balance. Free shopping waives a purchase cost. The map switches show locations. Shrines and quests still use the game’s normal completion flags. The installation uses the 1.4.3 definitions from [MyNXCheats](https://github.com/Arch9SK7/MyNXCheats).

World Maps shows the Sky, Surface, Depths and 22 dungeon or castle floors from your local game files. Select a layer or floor at the top. Use the zoom buttons or pinch to zoom, then scroll to pan. A yellow arrow marks Link on his current world layer. The north-up minimap follows Link during gameplay, including before he gets the Purah Pad. Toggle it under **View → Always Show Minimap**. Map display leaves exploration, fast travel and quest rewards under the game’s control.

The player folder is `~/Library/Application Support/Longshot/TotK/Player`. It holds the profile, saves, control configuration and cheat choices. Use the same install command for an update.

Choose **Choose equipment** in the cheat menu to place a piece of equipment in front of Link. Type an item name or select it from the list, then pick it up in the game. The menu uses the English names from your game files. It lists 698 named weapons, shields and armor variants in 1.4.3. The Master Sword follows its scripted acquisition. The game handles the pickup, inventory limits and first-use tutorials. We verified a weapon and a shield under Hyrule Castle. Other equipment, quest rewards and later regions still need playtesting.

## Mac playtest

On an M5 Max, the first Metal frame took 9.35 seconds with a fresh player folder and shader cache. An earlier build spent 27.7 seconds waiting for the whole pipeline archive before it showed the title. Longshot now loads the title pipelines first and prepares the rest in the background.

On the 240 Hz LG display with the 144 FPS limit, a macOS keyboard event moved Link 8.5 metres beneath Hyrule Castle. In 387 frames the game averaged 143.5 rendered FPS. The display showed 140.6 FPS on average, with a longest measured interval of 16.7 ms. The route had no captures or frame generation. These measurements cover the opening passage. The normal save path created two autosaves, and the game resumed beneath the castle on the next launch.

The equipment menu uses the 1.4.3 actor creation call. The gameplay and pause checks follow the game data identified in TotK Native. [Actor creation research](https://github.com/arnaldolima1/totk-recomp/blob/main/runtime/actor_spawn.c) · [TotK Native](https://github.com/AurelioB/totk-android/blob/main/games/totk/runtime/companion_snapshot.c)
