# Networkx Wise havi mentés macOS-en

A macOS `launchd` felhasználói feladata minden hónap **2-án 09:00-kor** indul. Az időpont a Mac helyi időzónáját követi. A kivonat hónapját a program Europe/Bratislava szerint állapítja meg. Január 2-án például az előző év decemberét dolgozza fel. A feladat közvetlenül Pythont és Playwrightot futtat, OpenAI-, Ollama- és MLX-hívás nélkül. [Apple LaunchAgent dokumentáció](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/CreatingLaunchdJobs.html)

A beállítás a Wise-értesítőből egyszer ellenőrzött havi ütemezési linket használja. A triggert a Mac naptára adja. Ha a Wise-ban új havi ütemezést hozol létre, frissítsd a `schedule-url` fájlt az új értesítő linkjével.

A cél a Networkx könyvelési gyökerén belül `YYYY/Qn_bankok/Wise/YYYY-MM`. A program ellenőrzi a profilt és a pontos hónaphoz tartozó letöltésgombot, majd a PDF fejlécében a céget, a teljes dátumtartományt és a devizát. Ellenőrzött hónapot kihagy. A letöltés hibája a helyi naplóba kerül.

## Telepítés és költöztetés

Az új Macen állítsd be a munkához használt helyi időzónát. Szükséges a Git, a Python 3.12 vagy újabb, a Node.js 22 vagy újabb, valamint a Google Chrome. A meglévő adatokhoz először állítsd helyre a Networkx könyvelési mappát, vagy szinkronizáld a használt helyről. A Git-tároló a futtatót és ezt a leírást adja.

```sh
wise_home="$HOME/.local/share/networkx-wise"
mkdir -p "$HOME/.local/share"
git clone --branch local-invoice-skills --single-branch https://github.com/HMRLKE/skill-distill.git "$wise_home"
cd "$wise_home"
python3 -m venv .venv
.venv/bin/python -m pip install -r skills/networkx-wise-statements/requirements.txt
npm --prefix skills/networkx-wise-statements/browser ci
```

Hozd létre ezeket a géphez tartozó fájlokat a `~/.config/networkx-wise/` mappában. A fájlok csak a megfelelő értéket tartalmazzák, külön sorban.

| Fájl | Érték |
| --- | --- |
| `accounting-root` | A Networkx könyvelési gyökér abszolút elérési útja, az évszám nélkül. |
| `schedule-url` | A Wise havi értesítőjében lévő letöltésgomb címe vagy annak Wise ütemezési célcíme. |
| `profile-dir` | A használni kívánt Chrome-profil könyvtárneve, pl. `Default` vagy `Profile 1`. A `chrome://version` oldalon a Profile Path utolsó eleme. |

Az adott Chrome-profilban telepítsd a hivatalos Playwright-bővítményt és jelentkezz be a Networkx Wise-fiókba. A bővítmény **Manage clients** oldalán lévő `PLAYWRIGHT_MCP_EXTENSION_TOKEN` értéket egyszer add meg a `set-token` parancsnak. A parancs rejtett bevitellel fogadja és a saját felhasználód által olvasható fájlban tárolja. Új profilon az ott megjelenő új tokent használd. A banki belépés és a böngészőmunkamenet a Chrome-ban marad. [Playwright Chrome-bővítmény](https://chromewebstore.google.com/detail/playwright-extension/mmlmfjhmonkocbjadbfplnigmagldckm) · [Playwright profil és token](https://github.com/microsoft/playwright/tree/main/packages/extension#using-your-unique-authentication-token)

```sh
cd "$HOME/.local/share/networkx-wise"
wise_job=skills/networkx-wise-statements/scripts/wise_launchd.py
.venv/bin/python "$wise_job" set-token
.venv/bin/python "$wise_job" doctor --browser
.venv/bin/python "$wise_job" install
.venv/bin/python "$wise_job" status
```

A `doctor --browser` megnyitja és ellenőrzi a Networkx havi Wise-oldalt. A telepítő a mostani checkout és venv útvonalát írja az új felhasználói LaunchAgentbe. Költözéskor a fenti lépésekből hozd létre újra a feladatot. Ha a korábbi Mac még használatban van, a régi feladatot a lenti paranccsal állítsd le.

## Napló és kézi pótlás

Kézi pótláshoz add meg a hiányzó hónapot. A felhasználói ütemezéshez aktív macOS-bejelentkezés szükséges. Ha a gép az ütemezéskor ki volt kapcsolva vagy a felhasználó nem volt bejelentkezve, pótold a kimaradt hónapot. Lejárt Wise-munkamenetnél jelentkezz be a kiválasztott Chrome-profilban, majd futtasd újra a hiányzó hónapot.

```sh
cd "$HOME/.local/share/networkx-wise"
.venv/bin/python skills/networkx-wise-statements/scripts/wise_launchd.py run --month 2026-11
tail -n 20 "$HOME/.local/state/networkx-wise/events.jsonl"
```

Az `events.jsonl` minden futásnál időpontot, hónapot, futásazonosítót és indítót rögzít. A `launchd` a telepített feladatot, a `manual` a fenti kézi parancsot jelenti. Új mentéskor elvárt lépések a `started`, `archive_check`, `playwright_started`, `playwright_completed` és az `archive_verified`. Meglévő PDF-eknél a `skipped` sor indoka `ALREADY_ARCHIVED`. A `blocked` sor tartalmazza a konkrét hibakódot. A macOS külön indítási naplója a `~/.local/state/networkx-wise/launchd.log`.

A feladat tartós leállítása ezen a Macen:

```sh
launchctl disable "gui/$(id -u)/local.networkx.wise-statements"
launchctl bootout "gui/$(id -u)/local.networkx.wise-statements"
```


## macOS-alkalmazásvédelem

A telepített feladat egy felhasználói LaunchAgent. A jogosultsági állapotát a `status`, a Wise-kapcsolatot a `doctor --browser`, egy konkrét hónap archiválását a `run --month YYYY-MM` mutatja. A feladat a Chrome-bővítményen keresztül kapcsolódik a profilon futó böngészőhöz. A visszajátszási teszt a Playwright saját headless böngészőjét indítja. A Mac alkalmazásvédelmi figyelmeztetésénél az ütemezett futás állapotát és az `events.jsonl` utolsó eseményét érdemes ellenőrizni.
