# stackchan-hermes-ko

[한국어](README.md) | English

![StackChan smiling beside a laptop](docs/stackchan.jpg)

*I took this photo of my StackChan. The face shown is my personal design. The repository includes the round robot face shown below.*

**Give the Hermes Agent you already use a body.**

StackChan listens, speaks and moves. Your existing Hermes Agent is its brain. You run a separate Docker voice server on your own NAS or PC. It transcribes Korean locally, identifies speakers and plays short acknowledgements while Hermes works. Text requiring fresh speech synthesis goes to your chosen external voice service.

## Ask Hermes to set it up

Paste this into your usual Hermes chat. New to Hermes? Start with the [official guide](https://hermes-agent.nousresearch.com/docs/).

> Download https://github.com/YW-Rainbow/stackchan-hermes-ko and read `AGENTS.md` and `skills/stackchan-hermes-ko/SKILL.md` first. Connect my StackChan to this existing Hermes instance. Preserve my settings, run setup and tests where you have permission, and walk me through only the steps I need to do. Never ask for keys in chat. Ask before replacing settings or flashing the robot.

If Hermes cannot run Docker, it can prepare the configuration and explain what to run on the host. You will need to connect the robot and enroll your voice. Downloading the repository alone does not install the server or skill.

- **Hermes Agent**: [Setup](docs/setup.md), [customization and updates](skills/stackchan-hermes-ko/SKILL.md). Detailed guides are in Korean.
- **OpenClaw and other agents**: [Adaptation notes](docs/other-agents.md) only. These integrations have not been tested.

## Watch the demo

[Demo video (YouTube Shorts)](https://youtube.com/shorts/72ZBuH_VsA0?si=UL2eASvVkIaO4ygm)

The face artwork and voice in the video are the author's personal settings. This repository ships the sample face below, and you choose the voice yourself.

![The public sample face in eight expressions](faces/sample/preview.png)

## What the robot does

- The robot sends speech to the server, and Hermes Agent writes the answer using its memory and tools. The robot only listens and speaks.
- The voice server transcribes Korean speech and reads answers aloud in Korean. The speech recognition model runs on a low-power NAS without a GPU.
- When a person stops talking, the server first plays a short pre-made acknowledgment that matches the transcribed words. Meanwhile Hermes writes the answer, and the server turns each sentence into speech and reads them one after another.
- The server identifies the speaker by voice. It sends everything the enrolled owner says to Hermes, and sends only light talk such as greetings and small talk from other people.
- The server handles shows, dancing, volume changes, greetings and head movements directly, without Hermes. During a show it changes head pose, facial expression and lights on the beat of the song.
- When a person asks "What is this?", the server takes a photo with the robot camera, gets a description, and Hermes answers from that description. The server does not store photos.
- When a person speaks only English, the robot answers in English.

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

- The voice server was tested only with the xiaozhi-esp32-server image `server_0.9.8`, and the firmware only with the official StackChan firmware v1.6.2 commit. With other versions, patches or code mount points may not match.
- There is no automatic update and no web installer. You start the server, build the firmware and flash the robot yourself.
- Speech recognition, acknowledgment rules and spoken volume commands are tuned for Korean.
- The official firmware's wake word feature does not support Korean. This setup turns the wake word off, and you touch the screen to start a conversation.
- Text-to-speech, photo description and the gatekeeper use Azure cloud services. Without a key the gatekeeper is off and everyone's speech goes to Hermes. You can switch text-to-speech to Typecast.
- Speaker identification is a convenience feature. It can be wrong when voices are similar, as in a family, and a recording of the owner's voice can pass. It is safer to allow the voice model in Hermes only the tools you would let anyone near the robot use.
- Exposing the server directly to the internet is not recommended. By default the server opens its ports only on a local network address.
- The robot's menus and settings screens are in English, and the firmware font has no Korean glyphs.
- Song audio and the tool that builds a choreography chart from a song are not included. The repository contains only two charts made from a virtual beat.

## Upstream projects and licenses

The original 'スタックチャン / Stack-chan' is an open source robot published by Shinya Ishikawa (ししかわ). This repository is built on M5Stack's official StackChan firmware and the projects below. Each repository's LICENSE file was checked directly in December 2026.

### Checked against the official LICENSE file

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

The patch files contain parts of the original code, so each patch follows the license of its original.

### Redistribution terms not checked

The materials below are not included in this repository. Download them from the original source and check its terms before use.

| Material | What was checked |
|---|---|
| SenseVoice speech recognition model ([FunAudioLLM/SenseVoice](https://github.com/FunAudioLLM/SenseVoice)) | The code is MIT. The model weights are stated to follow a separate license on the model card, which was not checked |
| CAM++ speaker identification model ([modelscope/3D-Speaker](https://github.com/modelscope/3D-Speaker)) | The code is Apache-2.0. The terms of the pretrained model were not checked |
| Azure Speech, Azure OpenAI, Typecast | Cloud services. Their terms apply, and generated audio files are not stored in this repository |

### License of this repository

The code, documents and sound effects made for this repository are under the [MIT](LICENSE) license. The patch files follow the upstream licenses above.

The round robot was generated with OpenAI image tools and assembled with separate eyes and mouths. [Upstream notices](LICENSES) cover StackChan, xiaozhi-esp32 and esp-ml307. This project patches esp-ml307 to use external memory for communication tasks.
