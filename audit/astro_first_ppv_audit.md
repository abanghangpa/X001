# Astro First (PPV) link audit — 2026-12-15

Scope: every entry labelled "Astro First (PPV)" in the source lists: 24 in `ip10.m3u` (adg-cloud) and 26 in `ip12.m3u` (Muji777). No other source has one.
History: all 1,115 commits of this repo (6–15 Dec 2026), including every version of every source list and of the hand-kept settings files.
Per-link detail: `astro_first_ppv_links.csv`. Replacement register: `astro_first_replacements.csv`.

Nothing in the playlists was changed by this audit.

## 1. URL normalisation

- **Syntax:** all 50 links are well-formed. There are no stray spaces, no unencoded characters, no double slashes, no default ports written out, no repeated or empty parameters, and no uppercase hosts.
- **Redundant parameters:** none. The only query strings are identifiers (`channelId`, `id`, `vid`) or account values (`uid`, `deviceMac` on cloudcdn). Removing any of them would change the destination, so none are proposed for removal.
- **Schemes:** 6 links use plain `http` (cloudcdn ×3, `31.43.191.125`, `125.227.210.55`, `iptv12k.com`). Their servers aren't known to serve https, so switching would change the destination.
- **Mixed http/https on one host:** the Astro host `linearjitp-playback.astro.com.my` appears with both schemes. ip11 lists some Astro links over `http`, but none of the PPV links. The arranger's link matching ignores the scheme, so those copies already merge.
- **Credentials in the URL:** slot 827 (`iptv12k.com:35461/<user>/<pass>/13562`) carries an account name and password in its path. It works as given, so this is noted only.

Result: no normalisation changes are needed. Every link is already in the form that reaches its destination.

## 2. Identifier audit (from the repository's own records only)

| Slot (ip10) | Identifier in the link | History in this repo |
|---|---|---|
| 795–799 | Astro linear service 5601–5605 | Same links also listed as ip10 "Astro 5601–5605" and ip9 (Dropbeaterz) "Astro Event CH1–5" |
| 808 | zapitv `STAR_CHANNEL` | only ever labelled 808 Astro First (PPV) |
| 809 | 3BB live 521 | only labelled 809 |
| 810–812 | cloudcdn channelId 133127 / 93753 / 93752 | only labelled 810–812 |
| 813 | stalker stream 34401 | link changed 12 Dec: was `125.227.210.55:1084` |
| 814, 815, 817 | 3BB live 112 / 411 / 110 | links changed 14 Dec: were `125.227.210.55` ports 3055 / 3052 / 1082 |
| 816 | `125.227.210.55:4049` (port only, no ID) | same host serves ip9 "SPOTV2 (A)" on port 8171 |
| 818–820 | worker IDs 349 / 353 / 22124 | only labelled 818–820 |
| 821, 825 | `163189` provider, IDs `lhyp` / `lhdy` | different IDs on two hosts of the same provider: related, not the same stream |
| 822 | freem3u vid 9901 | only labelled 822 (vid 112 elsewhere is unrelated to 3BB 112) |
| 823 | mytvnet `ftv` | only labelled 823 |
| 826 | Plex `LINEAR-59-HIYAH` | only labelled 826 |
| 827 | Xtream stream 13562 | only labelled 827 |

Four slots changed their link during the 10 days on record. adg-cloud's slot numbers are placeholders, not fixed channels.

**Muji777 (ip12).** Each link's proxy path ends in an 8-character code. That code is the first 8 characters of the SHA-256 hash of the original link. Matching those codes against every link in this repo's history:

- **22 of the 26 PPV entries** wrap a link that adg-cloud (ip10) listed, and 103 Muji777 links overall do. Muji777 is a proxy of adg-cloud's list, not an independent source.
- **Slot 807** wraps Astro QJ Feed 2 (linear 5135), and **slot 810** wraps Astro 30 Feed 2 (linear 5185). These are mislabelled as PPV.
- **Slots 813–817** still wrap the old `125.227.210.55` links that adg-cloud has since replaced.
- **Slots 811, 812, 824 and 825** match no link in this repo's history. They are left unidentified; no ID was guessed.

## 3. Duplicate analysis

- **Same link, different names:** slots 795–799 are byte-for-byte the links of "Astro 5601–5605" (ip10) and "Astro Event CH1–5" (ip9). The arranger already folds them into Astro Event CH1–5.
- **Same stream through a proxy:** the 22 resolved Muji777 PPV entries reach the same streams as the ip10 links they wrap. Redirects could not be followed from the audit machine, so these are matched by hash, not by resolving.
- **Same identifier, different link:** none within the PPV set. `163189` lhyp/lhdy and 3BB 112 vs freem3u vid 112 share a provider or a number only.

## 4. Replacement register

**No entries.** No authorised source (Astro itself) supplies a stream URL for an Astro First channel, and none of the 50 links has a verifiable Astro First identity in this repo's records:

- The only Astro-hosted links (linear 5601–5605) are also labelled as Astro Event channels, so their Astro First label is contested.
- Every other link is on a third-party server whose own identifiers name other channels: Star Channel, 3BB, FTV, Hiyah and others.

The 11 links in `scripts/verified_ppv.csv` were confirmed to play, not confirmed to be Astro First. Add a row to `astro_first_replacements.csv` only with an authorised source and identity evidence for that link.
