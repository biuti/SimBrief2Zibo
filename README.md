# SimBrief2Zibo for X-Plane 12

![Simbrief2Zibo widgets](docs/images/widgets.jpg)

Fetch latest user OFP Data from SimBrief and creates the file ZIBO B737-800 modified and LevelUp B737NG Series require for the UPLINK and CO ROUTE features.

## Features
- Creates the _b738x.xml_ file needed for Zibo ver.5.6+ UPLINK feature from latest SimBrief OFP
- To use standard CO ROUTE option, if a recent flightplan file for the flight is not available, it downloads the fms file with the name reported in plugin widget, **adding DEP and ARR procedures if available in XML file**
- working web url for **D-ATIS** widget
- added support for LevelUp B737NG series (U1 and U2)
- **NEW** creates a PDF version of the OFP in OFP folder in _AviTab_ (if AViTab is detected)

## How to use
It works only with **Zibo B737-800 modified** and **LevelUp B737NG series**.\
The plugin uses the aircraft path to recognize the aircraft, so _B737-800X_ or _LevelUp_ need to be present in the path.For example:
```
- x-plane 12
    - Aircraft
        - Zibo
            - B737-800X
        - LevelUp
            - 737NG Series V2
```
It requires user SimBrief Pilot ID to work. Just save it in the plugin settings.
> [!NOTE]
> Pilot ID is a number, you can find it in your SimBrief Account Settings.
> Not your username, nor your password

When a valid aircraft is selected, **at the gate with engines off**, the plugin will start to look for latest OFP on SimBrief.

It will then create the xml file needed for the **UPLINK** function, and look for a suitable flightplan for the **CO ROUTE** function. 
You don't need to move or delete any file, the plugin manages them on its own.
Checks for fms or fmx files with _originICAO_ and _destinationICAO_ in filename. If it doesn't find one **(created in the last 48 hours)**, it downloads the fms file from SimBrief with name _OriginICAODestinationICAO_.
The plugin will also try to add departure and arrival information found in the xml file to the downloaded fms file.

If a Navigraph flight plan for the flight is found, it will not be overwritten, so you'll probably have departure and arrival procedures available using the CO ROUTE function.

If you start X-Plane before creating the OFP in SimBrief, or you need to change it, you can still do so **as long as you are on the ground with both engines off**. Create the new OFP and then click the **RELOAD** button on the plugin widget. The process could take up to 20 seconds.

> [!IMPORTANT]
> **If your flight plan file for the CO ROUTE feature has been created more than 48 hours before the flight, it will be overwritten with a new one downloaded from SimBrief**

Once the engines are started, the plugin will stop looking for a plugin until on the ground and with engines cutoff again, then will look for a new turnaround OFP.

### Turnaround flights
as soon as you are at the gate with both engines off, the plugin will delete the old OFP info in the widget and will start looking for a new one in SimBrief.
During the flight the plugin goes in a standby mode to not interfere with the flight (it wouldn't anyway as it is really light, but anyway) so it could take up to a couple of minutes from when you shut down engines at the gate. It will look then on SimBrief until it detects a NEW OFP that you will create meanwhile.

### Recognized OFP Layouts
I implemented LIDO and the layouts for airlines which have B738 in service today or recently:
- AAL
- ACA
- DAL
- KLM
- RYR
- SWA
- THY
- UAL 2018

> [!NOTE]
> **AAL** has no descent winds section at all in its OFP (checked on a real OFP: the only winds in it are the per-waypoint ones of the navigation log), so the UPLINK descent winds are left blank. QFA apparently has none either.

### D-ATIS Widget
This plugin has a Digital ATIS widget.
It displays latest D-ATIS for departure and destination in airports equipped with it.

The D-ATIS comes from [atis.guru](https://atis.guru), which only keeps what a user has requested there, so the widget shows when it was collected and how old it is. A month-old text is not a current ATIS.

## Requirements
- MacOS 10.14, Windows 7 and Linux kernel 4.0 and above
(tested using macOS 14.8.9)
- X-Plane **12.4 and above** (not tested with previous versions, may work) 
- pbuckner's [XPPython3 plugin **4.8.0 or above**](https://xppython3.readthedocs.io/en/latest/index.html) (tested using version 4.8.0)
- [Zibo B737-800 Modified](https://forums.x-plane.org/index.php?/forums/forum/384-zibo-b738-800-modified/) for X-Plane 12 **ver. 4.04** and above (**may be compatible with some previous versions**) or [LevelUp B737NG Series](https://forum.thresholdx.net/files/file/3865-levelup-737ng-series/) for X-Plane 12 **ver. U1 and U2**

> [!NOTE]
> **(*) [XPPython3](https://xppython3.readthedocs.io/en/latest/index.html) now contains all python needed libraries, so it won't be necessary to install Python on the machine anymore. Read carefully XPPython3 plugin documentation**

> [!IMPORTANT]
> **Starting from version 2.4, SimBrief2Zibo requires XPPython3 version 4.8.0 or above!\
If you wish to keep using previous versions (you really shouldn't), use previous versions of the plugin**

## Installation
Copy or move the whole folder _PI_SimBrief2Zibo_ to:

    X-Plane/Resources/plugins/PythonPlugins/

> [!IMPORTANT]
> Since version 2.4 the plugin is a folder (_PI_SimBrief2Zibo.py_, a _scripts_ package and _version.txt_), not a single file.
> **Delete the old _PI_SimBrief2Zibo.py_ from _PythonPlugins_** before installing it, or two copies of the plugin will be loaded.

### Automatic updates with the SkunkCrafts Updater

SimBrief2Zibo can be kept up to date with the free [SkunkCrafts Updater](https://updater.skunkcrafts.com) instead of copying the folder by hand.

**What you need**

- **The updater**, in one of its two forms. Use one, not both:
  - the **standalone client ver. 4.2+**  (recommended): it runs outside X-Plane;
  - the **in-game plugin**: version 2.5 or newer, installed in `X-Plane/Resources/plugins/SkunkCraftsUpdater` (not tested, should work);
- **SimBrief2Zibo installed once, by hand**, as described above. The updater recognises it through the `skunkcrafts_updater.cfg` file in the `PI_SimBrief2Zibo` folder, so do not rename, move or delete it.

**Updating**

1. Close X-Plane.
2. Open the SkunkCrafts Updater and select your X-Plane folder (standalone client).
3. Update SimBrief2Zibo when it is offered. Both Release and Beta channels are selectable in the updater interface.
4. Start X-Plane.

If something looks wrong after an update, delete the `PI_SimBrief2Zibo` folder, install the latest release again by hand, and let the updater take over from there.

> [!NOTE]
> XPPython3 will create the _PythonPlugins_ folder the first time XP12 runs with the plugin installed.
