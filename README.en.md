# stackchan-hermes-ko

[한국어](README.md) | English

![StackChan smiling beside a laptop](docs/stackchan.jpg)

**Give the Hermes Agent you already use a body.**

I wanted to analyze my voice on a system I control. Instead of using the preinstalled software and the manufacturer’s voice service, I adapted the official StackChan firmware source to connect the robot to my NAS.

You can run the voice server in Docker on your own NAS or PC. It transcribes Korean speech and identifies speakers locally. Your existing Hermes Agent responds to the transcript. If you use a hosted AI model, the provider may receive conversation text. Text for speech synthesis goes to the voice service you choose.

## Ask Hermes to set it up

Paste this into your usual Hermes chat. New to Hermes? Start with the [official guide](https://hermes-agent.nousresearch.com/docs/).

> Download https://github.com/YW-Rainbow/stackchan-hermes-ko and read `AGENTS.md` and `skills/stackchan-hermes-ko/SKILL.md` first. Connect my StackChan to this existing Hermes instance. Preserve my settings, run setup and tests where you have permission, and walk me through only the steps I need to do. Never ask for keys in chat. Ask before replacing settings or flashing the robot.

If Hermes cannot run Docker, it can prepare the configuration and explain what to run on the host. You will need to connect the robot and enroll your voice. Downloading the repository alone does not install the server or skill.

- **Hermes Agent**: [Setup](docs/setup.md), [customization and updates](skills/stackchan-hermes-ko/SKILL.md). Detailed guides are in Korean.
- **Already running StackChan with this repository?** Choose what to update in [Revision 18](#revision-18).
- **OpenClaw and other agents**: [Adaptation notes](docs/other-agents.md) only. These integrations have not been tested.

## Watch the demo

🔊 Unmute the video to hear StackChan's voice.

https://github.com/user-attachments/assets/bb8ee31d-f10e-45dc-8169-d8f5207e16e6

[▶ Watch the StackChan demo on YouTube Shorts](https://youtube.com/shorts/72ZBuH_VsA0?si=UL2eASvVkIaO4ygm)

The face artwork and voice in the video are the author's personal settings. This repository ships the sample face below, and you choose the voice yourself.

![The public sample face in eight expressions](faces/sample/preview.png)

## What the robot does

- Once a conversation is open, you can interrupt a spoken answer without touching the screen again. Say “잠깐만” (“hold on”) to stop playback. With [multi-speaker mode](docs/listening.md), nearby conversations are less likely to interrupt an answer.
- The robot sends speech to the server, and Hermes Agent writes the answer using its memory and tools. The robot only listens and speaks.
- The voice server transcribes Korean speech and reads answers aloud in Korean. The speech recognition model runs on a low-power NAS without a GPU.
- When a person stops talking, the server first plays a short pre-made acknowledgment that matches the transcribed words. Meanwhile Hermes writes the answer, and the server turns each sentence into speech and reads them one after another.
- The server identifies the speaker by voice. It sends everything the enrolled owner says to Hermes, and sends only light talk such as greetings and small talk from other people.
- The server handles shows, dancing, volume changes, greetings and head movements directly, without Hermes. During a show it changes head pose, facial expression and lights on the beat of the song.
- When a person asks "What is this?", the server takes a photo with the robot camera, gets a description, and Hermes answers from that description. The server does not store photos.
- When a person speaks only English, the robot answers in English.

## Revision 18

StackChan already supported voice interruption. While adapting the firmware for Korean conversations, custom expressions and dance routines, I ran short of memory and temporarily disabled the feature.

After reducing memory use, I restored voice interruption. Tap the screen to start a conversation. From then on, you can ask your next question while the robot is still talking.

Decimals, prices and times are also less likely to be split in the middle when read aloud.

The linked guides are in Korean. If you do not read Korean, ask Hermes to walk you through them using the setup message above.

| Your situation | What to do |
|---|---|
| Installing for the first time | Follow the [setup guide](docs/setup.md#설치는-음성-서버-펌웨어-목소리-등록-순서로-합니다): voice server, firmware, then voice enrollment. Revision 18 is included |
| Already set up, updating the server only | Follow the [server update](docs/setup.md#서버-업데이트). You get the number reading fix and a setting that stops sending speaker details to MCP endpoints. Voice interruption stays off |
| Already set up, and you want voice interruption | Update the server, then [update the robot](docs/setup.md#기기-업데이트). On Windows, prepare firmware built with your own server URL and the official esptool first. You can then use the [batch files](firmware/pc/README.md) |
| Something went wrong after updating | Follow the [rollback order](docs/setup.md#문제가-생기면-되돌리는-순서) |

- **Your first words may be missed.** Stopping an answer is not the same as hearing your whole sentence. Words that overlap the robot's voice may be dropped or misheard, and nothing in this revision recovers them. If that happens, repeat the question from the start once the robot stops.
- "Revision 18" is this repository's own name for the setup that includes patches up to number 18. It is not an official StackChan version. It builds on official firmware v1.6.2 and voice server `server_0.9.9`. See the [change log](CHANGELOG.md) (in Korean).

## Tested setup

I ran the voice server in Docker on a Synology NAS with an Intel Celeron J4125 and no GPU. I added 8 GB of RAM to the original 2 GB, bringing the NAS total to 10 GB. This is the setup I used for [latency measurements](docs/response-speed.md), not a minimum requirement.

## Diagram

```mermaid
flowchart LR
  R["StackChan robot<br/>(CoreS3, firmware with this repository's patches)"]
  subgraph S["Voice server (xiaozhi-esp32-server image + custom code)"]
    V["End-of-speech detection<br/>Silero VAD"] --> A["Speech recognition<br/>SenseVoice"]
    V --> P["Speaker identification<br/>CAM++"]
    A --> D{"Can the server<br/>handle it directly?"}
    P --> G
    D -- "show, dance, volume, head, camera" --> B["Body movement and shows"]
    D -- "anything else" --> G["Gatekeeper<br/>light talk only for non-owners"]
    G --> F["Acknowledgment<br/>pre-made audio"]
    T["Text-to-speech<br/>one sentence at a time"]
  end
  H["Hermes Agent<br/>memory, tools, skills"]
  R -- "WebSocket: speech audio" --> V
  G -- "OpenAI-compatible API" --> H
  H -- "answer streamed by sentence" --> T
  F --> R
  T --> R
  B -- "face, head and light commands" --> R
```

## Guides

The topic guides are written in Korean.

| Document | Contents |
|---|---|
| [Setup and structure](docs/setup.md) | How official source, patches and personal settings are separated, installation order, connecting Hermes, replacing the face, following official updates, editing with AI coding tools |
| [When answers are slow](docs/response-speed.md) | Acknowledgment versus main answer, speech recognition and speech synthesis, how latency was reduced on a low-power NAS and which settings to change |
| [When the robot reacts wrongly](docs/listening.md) | Unfinished sentences, misheard names, other people's voices and the robot's own voice, settings that limit use to the owner |
| [Head, eyes, mouth, lights and shows](docs/body.md) | How servo, mouth shape, expressions and lights were tuned, and how to sync movement to the beat of a song |
| [Voice server](voice-server/README.md) | Server installation, configuration, least privilege, offline tests |
| [Firmware](firmware/README.md) | Building the official firmware, applying patches, flashing and restoring the robot |
| [Patch list](firmware/official-overlay/README.md) | What each patch does, and the picture face skin |
| [Sample face](faces/sample/README.md) | Building face assets and replacing them with your own face |
| [Sound effects](firmware/sfx/README.md) | Synthesizing sound effects and adding them to the firmware |

## Limitations to know before you start

- The voice server now uses `server_0.9.9`. [Offline tests](voice-server/README.md) use upstream 0.9.8 and 0.9.9 code for speech interruption and number handling. We tested voice interruption on a physical StackChan with a 0.9.9 server in our development setup. We haven’t tested a fresh install from this repository through to a conversation on the robot. The firmware patches target official StackChan v1.6.2.
- The Windows tools have only been tested with a simulated device in PowerShell 7 on Linux. They have not been tested in Windows PowerShell 5.1 or with a robot connected over USB.
- There is no automatic update and no web installer. You start the server, build the firmware and flash the robot yourself.
- Speech recognition, acknowledgment rules and spoken volume commands are tuned for Korean.
- The official firmware's wake word feature does not support Korean. This setup turns the wake word off, and you touch the screen to start a conversation.
- Text-to-speech, photo description and the gatekeeper use Azure cloud services. Without a key the gatekeeper is off and everyone's speech goes to Hermes. You can switch text-to-speech to Typecast.
- Speaker identification is a convenience feature. It can be wrong when voices are similar, as in a family, and a recording of the owner's voice can pass. It is safer to allow the voice model in Hermes only the tools you would let anyone near the robot use.
- Exposing the server directly to the internet is not recommended. By default the server opens its ports only on a local network address.
- The robot's menus and settings screens are in English, and the firmware font has no Korean glyphs.
- Song audio and the tool that builds a choreography chart from a song are not included. The repository contains only two charts made from a virtual beat.

## Upstream projects and licenses

The original 'スタックチャン / Stack-chan' is an open source robot published by Shinya Ishikawa (ししかわ). This repository is built on M5Stack's official StackChan firmware and the projects below.

### Upstream projects and references

| Project | License | How this repository uses it |
|---|---|---|
| [m5stack/StackChan](https://github.com/m5stack/StackChan) | MIT for the `firmware/` folder (`firmware/LICENSE`). There is no LICENSE file at the repository root | Base of the firmware. The source is not included; the patches contain parts of the original code |
| [78/xiaozhi-esp32](https://github.com/78/xiaozhi-esp32) | MIT | Voice chat part of the firmware. The patches contain parts of the original code |
| [78/esp-ml307](https://github.com/78/esp-ml307) | Apache-2.0 | Firmware network component. `firmware/official-overlay/esp-ml307-psram-tasks.patch` contains parts of the original code |
| [xinnan-tech/xiaozhi-esp32-server](https://github.com/xinnan-tech/xiaozhi-esp32-server) | MIT | Voice server. The official image is used as is, with only the `voice-server/custom/` code mounted into it |
| [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent) | MIT | The brain. Installed separately and not included |
| [dax8it/nous-girl-stackchan](https://github.com/dax8it/nous-girl-stackchan) | MIT. Character artwork is excluded from MIT | Its way of connecting robot, voice server and Hermes API was used as a reference |
| [espressif/esp-idf](https://github.com/espressif/esp-idf) | Apache-2.0 | Firmware build tool. Not included |
| [k2-fsa/sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | Apache-2.0 | Runs speech recognition and speaker identification. Not included |
| [snakers4/silero-vad](https://github.com/snakers4/silero-vad) | MIT (per the LICENSE file) | End-of-speech detection. The copy inside the voice server image is used |
| [stack-chan/stack-chan](https://github.com/stack-chan/stack-chan) | Apache-2.0 | The original Stack-chan. No code was taken from it |

### License of this repository

The [MIT License](LICENSE) covers the original code and documentation, [synthesized robot notification sounds](firmware/sfx/README.md) and [round robot sample images](faces/sample/) created for this project. The sample images were generated with OpenAI image tools and assembled with separate eyes and mouths.

Upstream code in the patches remains subject to its original licenses. [Upstream notices](LICENSES) cover StackChan, xiaozhi-esp32 and esp-ml307. This project patches esp-ml307 to use external memory for communication tasks.

### Separately downloaded speech models

The SenseVoice speech recognition model and CAM++ speaker identification model are downloaded separately as described in the [setup guide](voice-server/README.md). Neither is bundled here. Each model’s own license governs its use and redistribution.
