# Lowsper Hub

**English** | [Français](README.md)

**Turn a meeting into work that is ready to approve, on your own server, with nothing sent anywhere.**

The Hub takes a recording, a [Lowsper](../README.md) note or a Meetily export. It proposes decisions,
actions, risks and open questions, each with **the exact sentence** it comes from. A person approves.
Only then does the Hub write Markdown notes, minutes, an email draft and a follow-up list.

![The review screen: one proposal, the point to check, and what was said](../docs/images/hub/a-valider.png)

*The company, the people and their words are made up for the demo.*

## Try it

You need Docker. Nothing else.

```bash
cd hub
cp .env.example .env
sudo chown -R 1000:1000 dossiers/savoir              # Linux only, when "id -u" is not 1000
docker compose up -d --build --wait
docker compose exec app lowsper-hub jeton-initial   # then open https://localhost:8443
docker compose exec app lowsper-hub demo            # ten fictional meetings, after the first account
```

The interface is in English or French. The full guide, with phone access, is in French:
[installation](../docs/hub/installation.md).

## What makes it different

- **No quote, no claim.** Code checks that every quoted sentence exists, character for character.
  The AI points at passages; it does not rewrite them.
- **Review on a single page.** One choice per line, one button, minutes ready to copy. Sentences that may
  have been missed are shown, the text can be corrected, an approval can be undone.
- **"Was it discussed again?"**: from a note, the three closest passages in later meetings, without AI. The
  right passage is there a little more than half the time ([measurements, in French](../docs/hub/mesures.md)).
  When the words repeat, the Hub asks by itself whether a decision was replaced or a promise kept.
- **Prepare the next one**: what is late and what awaits an answer, ready to copy as an agenda.
- **Nothing leaves.** The containers that read your meetings have no route to the Internet.
  `scripts/non-fuite.sh` checks it on your machine.
- **Useful without generative AI.** Rules do the groundwork; a local model is optional, started on demand and then unloaded.
- **A challenger** reviews the proposals and flags what looks wrong. It corrects nothing.
- **It tells voices apart, you name them.** Nothing about a voice is kept, or compared between meetings.
- **Your notes are yours.** Markdown you can read anywhere and edit by hand, never overwritten.
- **Audio is short-lived.** Deleted right after transcription, and after 24 hours at the latest.

<img src="../docs/images/hub/telephone-sombre-anglais.png" alt="Reviewing on a phone, dark theme" width="300">

## What it does not do

It sends no email, joins no call, recognizes no voice from one meeting to the next and ranks no one. It makes mistakes: that is
why someone approves.

## Lowsper or Lowsper Hub?

| | Lowsper | Lowsper Hub |
|---|---|---|
| For | one person, on their computer | a team |
| Setup | none, a page to open | a server with Docker |
| Used to | transcribe live | decide, find again, follow up |

They work independently. The Hub can watch the Lowsper notes folder.

## More

Documentation in French: [architecture](../docs/hub/architecture.md),
[security](../docs/hub/securite.md), [measurements](../docs/hub/mesures.md),
[change management](../docs/hub/conduite-du-changement.md), [case study](../docs/hub/etude-de-cas.md).
[Third-party components](THIRD_PARTY_LICENSES.md).

Development: `uv sync --locked`, then `scripts/verifier.sh`. MIT license.
