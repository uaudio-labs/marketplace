"""Tests for check_add_on.py's content checks, on .lunaaddon files built here (no network).

Run from the repo root: python3 -I -m unittest discover -s tests
"""

import json
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import check_add_on as c   # noqa: E402

MANIFEST = {"name": "Tidy Tracks", "id": "com.example.tidy", "html": "index.html", "width": 400, "height": 300}


def lunaaddon(files, manifest=MANIFEST):
    """A .lunaaddon holding manifest and files ({name: text or bytes}); its path."""
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "test.lunaaddon")
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        archive.writestr("index.html", "<p>Tidy Tracks</p>")
        for name, data in files.items():
            archive.writestr(name, data)
    return path


def scan(files, manifest=MANIFEST, ua_owned=False):
    problems, findings = [], {}
    c.check_file(lunaaddon(files, manifest), "test.lunaaddon", problems, findings, ua_owned)
    return problems, findings


class Profanity(unittest.TestCase):
    def test_a_clean_add_on_needs_no_review(self):
        problems, findings = scan({"main.js": "class Mixer { assert(x) { return 'Scunthorpe cocktail'; } }"})
        self.assertEqual(problems, [])
        self.assertEqual(c.content_review(findings), [])

    def test_a_word_in_a_file_is_found_with_its_line_and_masked(self):
        _, findings = scan({"main.js": "const a = 1;\n// this is shit\n"})
        self.assertEqual(findings["words"], ["test.lunaaddon/main.js:2 (s***)"])
        [reason] = c.content_review(findings)
        self.assertNotIn("shit", reason)

    def test_endings_case_and_separators(self):
        for text in ("FUCKING", "fuck_this", "bitches"):
            findings = {}
            c.scan_text(text, "x", findings)
            self.assertIn("words", findings, text)

    def test_words_inside_other_words_and_base64_are_ignored(self):
        findings = {}
        c.scan_text("cockpit cocked raccoon spices Dick " + "QUJDRGshitRUZH" * 30, "x", findings)
        self.assertEqual(findings, {})

    def test_an_add_on_name_is_checked(self):
        _, findings = scan({}, {**MANIFEST, "name": "Bullshit Detector"})
        self.assertIn("words", findings)


class Copyright(unittest.TestCase):
    def test_media_files_need_review(self):
        _, findings = scan({"sounds/hit.WAV": b"RIFF", "song.mid": b"MThd", "logo.png": b"\x89PNG"})
        self.assertEqual(findings["media_file"], ["test.lunaaddon/sounds/hit.WAV", "test.lunaaddon/song.mid"])

    def test_embedded_media_needs_review(self):
        _, findings = scan({"main.js": "new Audio('data:audio/wav;base64,UklGR')"})
        self.assertIn("media_uri", findings)

    def test_base64_media_without_a_data_uri_needs_review(self):
        _, findings = scan({"main.js": "const s = 'UklGRiQAAABXQVZF" + "A" * 300 + "';"})
        self.assertIn("media_uri", findings)

    def test_renamed_media_files_are_found_by_their_contents(self):
        _, findings = scan({"assets/blob.bin": b"RIFF\x24\x00\x00\x00WAVEfmt ", "data": b"ID3\x04rest",
                            "clip.dat": b"\x00\x00\x00\x18ftypmp42"})
        self.assertEqual(sorted(findings["media_file"]),
                         ["test.lunaaddon/assets/blob.bin", "test.lunaaddon/clip.dat", "test.lunaaddon/data"])

    def test_a_damaged_member_is_held_not_crashed_on(self):
        path = lunaaddon({})
        with zipfile.ZipFile(path, "a", compression=zipfile.ZIP_LZMA) as archive:
            archive.writestr("broken.js", "".join(f"{i * 7919 % 10007:05d} " for i in range(4000)))
        with open(path, "r+b") as f:   # corrupt the LZMA stream of the last member
            data = f.read()
            at = data.index(b"broken.js") + len(b"broken.js") + 200   # into its data, after the local header
            f.seek(at)
            f.write(b"\xff" * 64)
        problems, findings = [], {}
        c.check_file(path, "test.lunaaddon", problems, findings)
        self.assertIn("test.lunaaddon/broken.js (unreadable)", findings["unscanned"])

    def test_an_add_on_that_loads_a_web_page_needs_review(self):
        manifest = {k: v for k, v in MANIFEST.items() if k != "html"}
        _, findings = scan({}, {**manifest, "url": "https://example.com"})
        self.assertIn("url", findings)

    def test_confidential_notices_need_review(self):
        for notice in ("CONFIDENTIAL", "Do not distribute", "For internal use only"):
            _, findings = scan({"lib.js": f"/* Acme Inc. {notice} */"})
            self.assertIn("notice", findings, notice)

    def test_an_apache_notice_is_fine(self):
        _, findings = scan({"NOTICE.txt": "LUNA Builder SDK\nCopyright 2026 Universal Audio, Inc.\nLicensed under the Apache License, Version 2.0"})
        self.assertEqual(findings, {})

    def test_other_companies_marks_in_a_name_need_review(self):
        for name in ("Pro Tools Keys", "ProTools Keys", "SSL Bus Comp", "My 1176", "LA2A Helper", "AutoTune Lite",
                     "Apollo Twin Remote"):
            findings = {}
            c.scan_text(name, "name", findings, names=True)
            self.assertIn("trademark", findings, name)

    def test_ai_brands_in_a_name_need_review(self):
        # Stability's terms need written permission to use its names (review of #211).
        for name in ("Stable Audio Generator", "stable-audio-luna", "Claude Mix Assistant", "ChatGPT Mixer",
                     "ElevenLabs Voice Unit", "OpenAI Transcribe", "Google Gemini Chords", "Suno Importer"):
            findings = {}
            c.scan_text(name, "name", findings, names=True)
            self.assertIn("trademark", findings, name)

    def test_marks_glued_into_a_name_need_review(self):
        # Third review of #211: camel case is split before matching; the longest mark wins.
        for name, mark in (("ClaudeMix", "Claude"), ("LunaClaude", "Claude"), ("ChatGPTMixer", "ChatGPT"), ("LunaGPT", "GPT"),
                           ("OpenAIChords", "OpenAI"), ("SunoSync", "Suno"), ("ElevenLabsTTS", "ElevenLabs"),
                           ("StableAudioGen", "StableAudio"), ("ProToolsSync", "ProTools"), ("GPT Mixer", "GPT")):
            findings = {}
            c.scan_text(name, "name", findings, names=True)
            self.assertEqual(findings.get("trademark"), [f"name ({mark})"], name)
        for name in ("PushDesk", "MixPilot", "SoundLab", "StudioLo"):
            findings = {}
            c.scan_text(name, "name", findings, names=True)
            self.assertNotIn("trademark", findings, name)

    def test_everyday_words_that_are_also_ai_brands_are_not_marks(self):
        for name in ("Gemini Delay", "Mix Copilot", "Stable Mixer", "Mistral Wind Pad", "Llama Drums", "Grok the Groove"):
            findings = {}
            c.scan_text(name, "name", findings, names=True)
            self.assertNotIn("trademark", findings, name)

    def test_marks_are_only_checked_in_names_and_not_for_ua(self):
        findings = {}
        c.scan_text("works like Pro Tools", "notes", findings)
        c.scan_text("Apollo Twin Monitor", "name", findings, ua_owned=True, names=True)
        c.scan_text("Apollo GraphQL Mixer", "name", findings, names=True)
        self.assertEqual(findings, {})

    def test_large_files_are_reported_not_read(self):
        old = c.MAX_SCAN_BYTES
        c.MAX_SCAN_BYTES = 10
        try:
            _, findings = scan({"big.js": "x" * 11})
        finally:
            c.MAX_SCAN_BYTES = old
        self.assertIn("test.lunaaddon/big.js (too large)", findings["unscanned"])


class ThirdPartyTerms(unittest.TestCase):
    # SDK Controller 1.0.1's "Claude (your subscription)" provider, as its .lunaaddon shipped it:
    # it signed the user in with their Claude plan through Claude Code, which Anthropic's terms
    # don't allow a product to offer (1.0.2 took it out).
    SUBSCRIPTION = (
        "const claude = {\n"
        "  label: 'Claude (your subscription)',\n"
        "  keyHelp: 'Uses the Claude Pro or Max plan you sign in with. Nothing to pay beyond it, and no key.',\n"
        "  login: () => call('/claude/login'),\n"
        "};\n"
    )
    # The same Add On's API-key providers, which are fine.
    API_KEYS = (
        "const url = `${baseUrl || 'https://api.anthropic.com'}/v1/messages`;\n"
        "headers['x-api-key'] = apiKey;\n"
        "keyUrl: 'https://console.anthropic.com/settings/keys',\n"
        "keyHelp: 'Paid, billed to your OpenAI account. A ChatGPT subscription does not include API use.',\n"
        "baseUrl: 'https://api.openai.com/v1', google: 'https://generativelanguage.googleapis.com/v1beta/openai',\n"
        "keyUrl: 'https://aistudio.google.com/apikey', // Sign in to Claude Console to make a key\n"
    )
    # One example of each rule in rules/third_party_terms.txt.
    EXAMPLES = [
        "https://claude.ai/oauth/authorize?code=true",
        "https://console.anthropic.com/v1/oauth/token",
        "client_id: '9d1c250a-e61b-44d9-88ed-5944d1962f5e'",
        "if (token.startsWith('sk-ant-oat01-')) {}",
        "'anthropic-beta': 'oauth-2025-04-20'",
        "spawn(bin, ['auth', 'login', '--claudeai'])",
        "fetch('https://claude.ai/api/organizations')",
        "Use your Claude subscription",
        "https://auth.openai.com/oauth/authorize",
        "https://chatgpt.com/backend-api/conversation",
        "Sign in with ChatGPT",
        "const CLIENT_ID = 'app_EMoamEEZ73f0CkXaXp7hrann';",
        "https://cloudcode-pa.googleapis.com/v1internal:generateContent",
        "https://gemini.google.com/_/BardChatUi/data",
        "Works with your Google AI Pro plan",
        "https://api.github.com/copilot_internal/v2/token",
        '"network": ["freesound.org", "cdn.freesound.org"]',
        "exec('yt-dlp -x ' + url)",
        "Filter by licence: CC0, CC BY, CC BY-NC",
        "const KEY = 'sk-proj-AbCdEfGhIjKlMnOpQrStUvWxYz0123456789abcd';",
        "https://api.spotify.com/v1/tracks/1",
        "https://api-v2.soundcloud.com/tracks",
        "https://api.splice.com/samples",
        "https://studio-api.prod.suno.com/api/generate",
        "https://amp-api.music.apple.com/v1/catalog",
        "const [device] = await navigator.hid.requestDevice({ filters });",
        "The display protocol was reverse-engineered from USB captures.",
        "Skips the iLok check: bypasses the licence check on launch",
    ]

    def test_the_claude_subscription_provider_is_held_for_review(self):
        problems, findings = scan({"claude-subscription.js": self.SUBSCRIPTION})
        self.assertEqual(problems, [])
        self.assertEqual(findings["terms"], [
            "test.lunaaddon/claude-subscription.js:2 (Offers the user's Claude plan (Anthropic: third-party apps use API keys))"])
        reasons = c.content_review(findings)
        self.assertEqual(len(reasons), 3)
        self.assertIn("terms may not allow", reasons[0])
        self.assertIn("Other companies it names", reasons[1])
        self.assertIn("Claude (test.lunaaddon/claude-subscription.js", reasons[1])
        self.assertIn("https://code.claude.com/docs/en/legal-and-compliance, checked ", reasons[2])

    def test_a_key_in_the_code_is_held_and_never_shown(self):
        # Third review: a builder's own key passes the user-key rule, so any key-shaped string is held.
        keys = ["sk-proj-AbCdEfGhIjKlMnOpQrStUvWxYz0123456789abcd", "sk-ant-api03-AbCdEfGhIjKlMnOpQrStUvWxYz0123456789",
                "AIza" + "SyA1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q", "gsk_AbCdEfGhIjKlMnOpQrStUvWxYz0123456789abcdEFGH",
                "sk-or-v1-0123456789abcdef0123456789abcdef0123", "Bearer abcDEF0123456789ghiJKL0123456789xyz"]
        for key in keys:
            findings = {}
            c.scan_text(f"const auth = '{key}';", "main.js", findings)
            self.assertEqual(len(findings.get("terms", [])), 1, key)
            self.assertNotIn(key, " ".join(c.content_review(findings)))
        for placeholder in ("sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx", "`Bearer ${apiKey}`", "key.startsWith('sk-')"):
            findings = {}
            c.scan_text(placeholder, "main.js", findings)
            self.assertNotIn("terms", findings, placeholder)

    def test_api_keys_are_fine(self):
        _, findings = scan({"providers.js": self.API_KEYS})
        self.assertNotIn("terms", findings)
        # It names OpenAI, as context for a finding; on its own that holds nothing.
        self.assertEqual(c.content_review(findings), [])

    def test_every_rule_has_an_example_and_every_example_is_found(self):
        for why, pattern, _ in c.TERMS_RULES:
            self.assertTrue(any(pattern.search(e) for e in self.EXAMPLES), f"no example for: {why} | {pattern.pattern}")
        for example in self.EXAMPLES:
            findings = {}
            c.scan_text(example, "x", findings)
            self.assertIn("terms", findings, example)

    def test_a_network_host_in_the_manifest_is_found(self):
        _, findings = scan({}, {**MANIFEST, "network": ["freesound.org"]})
        self.assertEqual(findings["terms"], ["test.lunaaddon/manifest.json (Freesound API (commercial use needs a licence from UPF, Freesound's operator, with one key per application))"])

    def test_one_place_per_reason_in_a_file(self):
        findings = {}
        c.scan_text("claude.ai/oauth\n" * 20 + "9d1c250a-e61b-44d9-88ed-5944d1962f5e\nyt-dlp\n", "main.js", findings)
        self.assertEqual(findings["terms"], ["main.js:1 (Claude plan sign-in (Anthropic: third-party apps use API keys))",
                                             "main.js:22 (Downloads from YouTube (YouTube's terms forbid downloading))"])

    def test_ua_add_ons_and_release_notes_are_checked_too(self):
        findings = {}
        c.scan_text("Now works with your ChatGPT Plus plan", "the release's notes", findings, ua_owned=True)
        self.assertEqual(len(findings["terms"]), 1)

    def test_what_an_add_on_says_it_does_not_do_is_ignored(self):
        findings = {}
        c.scan_text("You may not copy it, nor decompile, reverse-engineer it.\nNo Claude subscription needed: bring an API key.\n"
                    "Never uses yt-dlp.", "LICENSE.txt", findings)
        self.assertNotIn("terms", findings)
        c.scan_text("We do not ship a keygen. The protocol was reverse engineered.", "README.md", findings)
        self.assertEqual(findings["terms"], ["README.md (Describes reverse engineering (check the maker's terms allow it))"])

    def test_passing_mentions_are_ignored(self):
        findings = {}
        c.scan_text("Anthropic's Claude API, OpenAI's ChatGPT, Gemini and Spotify are trademarks of their owners. "
                    "Sign in to Claude Console for a key.", "README.md", findings)
        self.assertNotIn("terms", findings)


class Hardware(unittest.TestCase):
    # PushDesk's helper (helper/Sources/Screen.swift), which drives Push 2's screen over USB.
    # It is in the repo, not the .lunaaddon, so only the source scan sees it.
    PUSHDESK = ("import IOUSBHost\n"
                "let VENDOR = 0x2982, PRODUCT = 0x1967\n")

    def source(self, files):
        """GitHub's zip of a tag ({path: text}, in one "<repo>-<tag>/" folder), scanned."""
        path = os.path.join(tempfile.mkdtemp(), "source.zip")
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in files.items():
                archive.writestr(f"pushdesk-luna-v1.0.0/{name}", data)
        findings = {}
        with zipfile.ZipFile(path) as archive:
            c.scan_source(archive, findings)
        return findings

    def test_a_helper_that_drives_a_controller_is_found_in_the_source(self):
        findings = self.source({"helper/Sources/Screen.swift": self.PUSHDESK,
                                "README.md": "Use an Ableton Push 2 as a control surface in LUNA.",
                                "node_modules/x/usb.js": "navigator.usb", "icon.png": "navigator.hid"})
        self.assertEqual(findings["terms"], ["source/helper/Sources/Screen.swift:1 "
                                             "(Talks to hardware directly over USB, HID, serial or Bluetooth (check its maker allows it))"])
        self.assertEqual(findings["hardware"], ["source/helper/Sources/Screen.swift:2 (Ableton: USB vendor 0x2982, "
                                                "publishes Push 2's USB display and MIDI interface)"])
        reasons = c.content_review(findings)
        self.assertEqual(len(reasons), 4)
        self.assertIn("Ableton (source/README.md)", reasons[2])
        self.assertIn("Ableton: https://github.com/Ableton/push-interface, checked ", reasons[3])

    def test_vendor_ids_in_every_spelling(self):
        for text, vendor in (("filters: [{ vendorId: 0x17cc }]", "Native Instruments: USB vendor 0x17CC"),
                             ("idVendor=6092", "Native Instruments: USB vendor 0x17CC"),
                             ("VID = 0x1234", "0x1234, a maker not in rules/hardware.txt")):
            findings = {}
            c.scan_text(text, "x", findings)
            self.assertIn(vendor, findings["hardware"][0], text)

    def test_sysex_to_a_maker(self):
        findings = {}
        c.scan_text("out.send([0xF0, 0x00, 0x21, 0x09, 0x00]);\nout.send([0xF0, 0x47, 0, 1]);\nout.send([0xF0, 0x7E, 0x7F]);\n"
                    "const perm = [240, 21, 10, 23, 190]; // a noise table, not SysEx\n", "main.js", findings)
        self.assertEqual(findings["hardware"], ["main.js:1 (Native Instruments: SysEx)", "main.js:2 (Akai Professional: SysEx)"])

    def test_the_sdk_bundle_and_tool_credits_name_no_one(self):
        # Third review: 79 of 91 listings "named" Yamaha only through the SDK's bundle, and many
        # named Claude only in "Built with Claude Code".
        _, findings = scan({"vendor/luna.global.js": "// Yamaha, Neve and Pro Tools presets",
                            "README.md": "Built with Claude Code.\nCo-Authored-By: Claude <noreply@anthropic.com>\n"})
        self.assertNotIn("brands", findings)
        _, findings = scan({"README.md": "Sends your mix to OpenAI for a second opinion."})
        self.assertEqual(list(findings["brands"]), ["OpenAI"])

    def test_brands_alone_are_comparisons_not_findings(self):
        _, findings = scan({"README.md": "Works the way Pro Tools and Ableton do. Built on the Universal Audio SDK.",
                            "main.js": "rows.splice(0, 1); splice_rows();"})
        self.assertEqual(c.content_review(findings), [])
        self.assertEqual(sorted(findings["brands"]), ["Ableton", "Pro Tools"])

    def test_ua_add_ons_name_no_other_companies_but_are_checked(self):
        findings = {}
        c.scan_text("navigator.hid; // for the Ableton Push", "main.js", findings, ua_owned=True, brands=True)
        self.assertIn("terms", findings)
        self.assertNotIn("brands", findings)


class Denials(unittest.TestCase):
    """What an Add On says it doesn't do, or no longer does, isn't a finding; anything else is."""
    # SDK Controller 2.0.1's CHANGELOG.md, which shipped in its .lunaaddon after the fix.
    CHANGELOG = ("## 2.0.1\n\n"
                 "**Removed:** using a Claude Pro or Max plan through Claude Code (taken out in 1.0.2). New installs\n"
                 "start on free Google Gemini.\n\n"
                 "## 1.0.2\n\nTook out the Claude subscription option.\n\n"
                 "## 1.0.1\n\nFound Claude Code wherever it was installed (since removed).\n")

    def terms(self, text, where="README.md"):
        findings = {}
        c.scan_text(text, where, findings)
        return findings.get("terms", [])

    def test_a_no_about_something_else_does_not_hide_the_use(self):
        # A comma ends the clause a denial governs, so these are all held (from review of #211).
        for text in ("No API key needed, just sign in with your Claude subscription.",
                     "No key, just your Claude Pro plan.",
                     "Not an API key: sign in with ChatGPT instead.",
                     "Don't paste a key. Use your Claude Max plan.",
                     "No keys, use your Claude Max plan",
                     "No API key, your Claude subscription works",
                     "No setup, sign in with your Claude subscription",
                     "Without an API key, your ChatGPT Plus plan covers it",
                     "Dropped API keys, use your Claude Pro plan",
                     "Removed key entry, sign in with ChatGPT",
                     # Third review: a denial counts only with little words between it and the use.
                     "No keys with your Claude Max plan",
                     "Without an API key your ChatGPT Plus plan covers it",
                     "Never fear, your Claude Pro plan works"):
            self.assertNotEqual(self.terms(text), [], text)

    def test_a_fixed_add_on_is_not_held_by_its_own_changelog(self):
        self.assertEqual(self.terms(self.CHANGELOG, "SDK Controller/CHANGELOG.md"), [])
        self.assertEqual(self.terms("Removed: the Claude (your subscription) provider.", "the release's notes"), [])

    def test_items_under_a_removed_heading_in_a_changelog(self):
        text = "## [2.0.0]\n### Removed\n- Claude (your subscription), and sign-in with your Claude plan\n"
        self.assertEqual(self.terms(text, "CHANGELOG.md"), [])
        # Only a changelog's headings count: elsewhere a heading could hide what the Add On does.
        self.assertNotEqual(self.terms(text, "README.md"), [])
        self.assertNotEqual(self.terms(text + "### Added\n- Claude (your subscription)\n", "CHANGELOG.md"), [])

    def test_only_the_list_under_an_exact_removed_heading_counts(self):
        # From review of #211: each of these, as release notes, still offers the plan.
        for text in ("## Removed the API key step\n- Sign in with your Claude subscription instead\n",
                     "### Fixed dropped notes\n- Also: sign in with your Claude Pro plan to chat\n",
                     "## Removed\n- old onboarding\n\nNew: sign in with your Claude subscription.\n",
                     # Third review: an item that names what replaced the removed thing.
                     "## Removed\n- The API key box. Sign in with your Claude subscription now.\n"):
            self.assertNotEqual(self.terms(text, "the release's notes"), [], text)
        text = "## Deprecated\n\n- Claude (your subscription),\n  which used your Claude Pro plan\n- old onboarding\n"
        self.assertEqual(self.terms(text, "the release's notes"), [])

    def test_a_licence_that_forbids_it(self):
        self.assertEqual(self.terms("You may not copy, modify or reuse its code, nor decompile, reverse-engineer it."), [])
        self.assertEqual(self.terms("You may not copy, modify or reverse engineer it."), [])
        self.assertEqual(self.terms("Doesn't use your Claude Pro plan. We do not ship a keygen."), [])


class NetworkHosts(unittest.TestCase):
    def hosts(self, *hosts):
        _, findings = scan({}, {**MANIFEST, "network": list(hosts)})
        return findings

    def test_an_unreviewed_host_is_held(self):
        findings = self.hosts("api.example-new-service.com")
        self.assertEqual(findings["network"], ["test.lunaaddon: the manifest's Add On: api.example-new-service.com (not on the reviewed list)"])
        self.assertIn("nobody has reviewed yet", c.content_review(findings)[0])

    def test_a_top_level_network_is_every_entry_s_default(self):
        # From review of #211: dawnchorus-audio/ai-voice-sound-unit's shape. LUNA applies a
        # top-level "network" to each entry without its own; an entry's own (even []) wins.
        manifest = {"network": ["api.elevenlabs.io", "storage.googleapis.com"],
                    "add_ons": [{k: v for k, v in MANIFEST.items()}, {**MANIFEST, "id": "com.example.other", "network": []}]}
        _, findings = scan({}, manifest)
        self.assertEqual([h.split(" (")[0] for h in findings["network"]],
                         ["test.lunaaddon: Add On 1: api.elevenlabs.io", "test.lunaaddon: Add On 1: storage.googleapis.com"])
        self.assertIn("voice cloning needs rights to the voice", findings["network"][0])

    def test_a_network_entry_that_is_not_a_host_name_is_reported(self):
        findings = self.hosts_in({**MANIFEST, "network": [{"host": "api.groq.com"}]})
        self.assertEqual(findings["network"], ['test.lunaaddon: the manifest\'s Add On: {"host": "api.groq.com"} (not a host name: LUNA ignores it)'])

    def test_a_network_written_as_a_string_is_held(self):
        self.assertEqual(self.hosts_in({**MANIFEST, "network": "api.example-new-service.com"})["network"],
                         ["test.lunaaddon: the manifest's Add On: api.example-new-service.com (not on the reviewed list)"])

    def hosts_in(self, manifest):
        return scan({}, manifest)[1]

    def test_a_claude_or_chatgpt_web_host_is_held_even_without_a_path(self):
        for host in ("claude.ai", "chatgpt.com"):
            self.assertIn("network", self.hosts(host), host)

    def test_a_reviewed_host_passes(self):
        ok = [h for h, (hold, _, _) in c.NETWORK_HOSTS.items() if not hold]
        self.assertTrue(ok)
        self.assertNotIn("network", self.hosts(*ok))

    def test_a_user_key_sent_only_to_the_service_is_ok_unless_its_terms_exclude_consumers(self):
        # Review of #211: where terms don't address apps taking a user's key, the key going only
        # to that service from the user's computer is "ok" (OpenAI, Stability); a service whose
        # terms exclude consumers stays "hold" (Gemini API, Groq).
        for host in ("api.openai.com", "api.stability.ai", "openrouter.ai", "api.anthropic.com"):
            self.assertFalse(c.NETWORK_HOSTS[host][0], host)
        for host in ("generativelanguage.googleapis.com", "api.groq.com", "api.elevenlabs.io",
                     "storage.googleapis.com", "api.gumroad.com"):
            self.assertTrue(c.NETWORK_HOSTS[host][0], host)

    def test_a_held_host_says_why_and_where_the_reading_is_from(self):
        held = next(h for h, (hold, _, _) in c.NETWORK_HOSTS.items() if hold)
        findings = self.hosts(held)
        reasons = c.content_review(findings)
        self.assertIn(c.NETWORK_HOSTS[held][1], reasons[0])
        self.assertIn(c.NETWORK_HOSTS[held][2], reasons[-1])


class Readings(unittest.TestCase):
    def test_every_rule_has_a_terms_link_and_a_checked_date(self):
        # Loading the rules checks this; here, that each reading parses and none is in the future.
        today = __import__("datetime").date.today().isoformat()
        readings = ([r for _, _, r in c.TERMS_RULES] + [r for _, _, r in c.USB_MAKERS.values() if r]
                    + [r for _, _, r in c.SYSEX_MAKERS.values() if r] + [r for _, _, r in c.NETWORK_HOSTS.values()])
        for r in readings:
            url, checked = r.split(", checked ")
            self.assertTrue(url.startswith("https://"), r)
            self.assertLessEqual(checked, today, r)

    def test_a_rule_without_a_link_or_date_is_refused(self):
        for url, checked in (("", "2026-12-01"), ("https://example.com", ""), ("http://example.com", "2026-12-01")):
            with self.assertRaises(ValueError):
                c.reading(url, checked, "rules/x.txt:1")

    def test_the_comment_shows_each_reading(self):
        why, pattern, source = c.TERMS_RULES[0]
        findings = {}
        c.scan_text(next(e for e in ThirdPartyTerms.EXAMPLES if pattern.search(e)), "main.js", findings)
        self.assertIn(f"{why}: {source}", c.content_review(findings)[-1])


class Rights(unittest.TestCase):
    def test_ticked(self):
        self.assertTrue(c.ticked("- [X] I made everything in this Add On"))
        self.assertTrue(c.ticked("- [x] I made everything in this Add On"))
        self.assertFalse(c.ticked("- [ ] I made everything in this Add On"))
        self.assertFalse(c.ticked(None))

    def event(self, issue):
        path = os.path.join(tempfile.mkdtemp(), "event.json")
        with open(path, "w") as f:
            json.dump({"issue": issue}, f)
        return path

    def test_universe_is_recognised_by_its_bot_user(self):
        # As GitHub sends the issues Universe opens: no performed_via_github_app.
        bot = {"login": "ua-universe-marketplace[bot]", "id": c.UNIVERSE_BOT_ID, "type": "Bot"}
        self.assertTrue(c.opened_by_universe(self.event({"user": bot, "performed_via_github_app": None})))
        self.assertTrue(c.opened_by_universe(self.event({"performed_via_github_app": {"id": c.UNIVERSE_APP_ID}})))

    def test_nobody_else_is_universe(self):
        lookalike = {"login": "ua-universe-marketplace", "id": 12345, "type": "User"}
        self.assertFalse(c.opened_by_universe(self.event({"user": lookalike})))
        self.assertFalse(c.opened_by_universe(self.event({"user": {"id": c.UNIVERSE_BOT_ID, "type": "User"}})))

    def test_an_unticked_box_fails_before_anything_is_fetched(self):
        result = c.check("not a url", rights_confirmed=False)
        self.assertIn("Rights", result["problems"][0])


class Comment(unittest.TestCase):
    def test_a_passing_submission_with_findings_says_it_will_be_reviewed(self):
        result = {"ok": True, "full_name": "a/b", "tag": "v1", "problems": [], "files": [],
                  "review": ["Audio, video, MIDI or sample files, which may be someone else's recordings: `x.wav`."]}
        text = c.markdown(result)
        self.assertIn("✅", text)
        self.assertIn("A maintainer will review it", text)

    def test_names_cannot_break_out_of_code_spans(self):
        [reason] = c.content_review({"media_file": ["a`@someone`.wav"]})
        self.assertNotIn("`@someone`", reason)


if __name__ == "__main__":
    unittest.main()
