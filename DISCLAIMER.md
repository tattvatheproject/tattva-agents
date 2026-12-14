# Disclaimer and content notice

## What this repository is

Tattva is a **non-commercial capstone project** built to learn and demonstrate agentic AI
engineering: retrieval, LLM-as-judge evaluation, bounded self-revision, and guardrails. It is
not a product or a service, is not offered for sale, and earns no revenue. Nothing here is
hosted for the public to use.

## Ownership of the videos

- **All YouTube videos, their audio, captions and transcripts are owned by their respective
  creators and rights holders.** No ownership of any of them is claimed here.
- Tattva does not download, store or redistribute video or audio. It reads the English captions
  that the creator or YouTube already publishes and turns them into a **local copy of study
  notes** for the person running it, with every note linked back to the original video at its
  timestamp, so the viewer is sent to the creator's own video.
- The notes summarise and point to the source; they are not a substitute for watching it.
  Please watch, like and subscribe to the original creators.

## Transcripts are not stored here

This repository does **not** contain the transcripts of the videos below. It keeps only
`data/transcripts.manifest.json`: each video's ID, link and a fingerprint (`content_sha256`) of
the caption version the benchmark used. Anyone reproducing the results fetches the captions to
their own machine with `tattva-fetch-transcripts`, which checks them against that fingerprint.
The saved results hold only the AI-written notes and the judge's verdicts on them, each note
linked to its moment in the original video.

## Videos used

| Video ID | Title | Channel |
| --- | --- | --- |
| `31GUkCBD-Uc` | Building Closed-Loop Evals for a Multimodal Agent at Scale | AI Engineer |
| `OYvlznJ4IZQ` | 20 AI Concepts Explained in 40 Minutes | Gaurav Sen |
| `aircAruvnKk` | But what is a neural network? \| Deep learning chapter 1 | 3Blue1Brown |
| `eMlx5fFNoYc` | Attention in transformers, step-by-step \| Deep Learning Chapter 6 | 3Blue1Brown |
| `hX140a5klW0` | AI Writes Code Faster Than Uber Can Merge It | AI Engineer |
| `i1tZN41VKcE` | Uber: Leading engineering through an agentic shift | The Pragmatic Engineer |
| `iVCDIOf7vXw` | Building a Debugging Agent Harness at Uber | Agentic AI Foundation |
| `kCc8FmEb1nY` | Let's build GPT: from scratch, in code, spelled out. | Andrej Karpathy |
| `mIlw5j3WyVk` | StatQuest: Random Forests Part 2: Missing data and clustering | StatQuest with Josh Starmer |
| `wjZofJX0v4M` | Transformers, the tech behind LLMs \| Deep Learning Chapter 5 | 3Blue1Brown |
| `LPZh9BOjkQs` | Large Language Models explained briefly (pilot) | 3Blue1Brown |
| `MDUYSMJmi8A` | Uber's AI infra, from the inside (pilot) | The Pragmatic Engineer |
| `s9Qh9fWeOAk` | System Design was HARD until I Learned these 30 Concepts (pilot) | Ashish Pratap Singh |

Watch any of them at `https://www.youtube.com/watch?v=<Video ID>`.

## Removal on request

If you are a creator or rights holder and would like your video, or the notes and excerpts
from it, removed from this repository, please open an issue. It will be removed promptly, with
no questions asked.

## No affiliation or endorsement

This project is not affiliated with, endorsed by or sponsored by YouTube, Google, any of the
creators or channels above, or any company mentioned in their videos (including Uber), nor by
Anthropic, OpenAI or any other model provider. YouTube is a trademark of Google LLC; all other
names and trademarks belong to their owners. Mentioning a company or creator does not imply
any relationship with them.

## Use of the code

- Anyone who runs Tattva is responsible for using it only on content they are allowed to use,
  and for following YouTube's Terms of Service and the copyright law that applies to them.
  Keep the notes it produces for personal study, and do not republish creators' content.
- Notes and scores are produced by AI models and **may contain errors**. They reflect the
  creators' content as interpreted by a model, not the views of the project authors, and are
  not professional, financial, legal or technical advice.
- The code is provided **as is**, without warranty of any kind, and the authors accept no
  liability for how it is used.
