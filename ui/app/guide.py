"""What the Guide page of the app says: everything Jarvis can do, with examples, the AI models behind it, and how to get keys.

Each section has cards: title, text, `say` (examples you can click), `steps`, `link` (label, address), `key` (shows whether it's set)
and `chip` (a small label). The AI models come from config.yaml, so the Guide stays right when those change.
"""
from __future__ import annotations

SERVICES = {"groq": "Groq", "cloudflare": "Cloudflare", "gemini": "Google Gemini", "openrouter": "OpenRouter"}
KEY_PAGES = {   # where each service makes a new key
    "groq": "https://console.groq.com/keys",
    "cloudflare": "https://dash.cloudflare.com/?to=/:account/ai/workers-ai",
    "gemini": "https://aistudio.google.com/apikey",
    "openrouter": "https://openrouter.ai/settings/keys",
}

_KEY_FILE = "In Jarvis, click \"Open the key file\" below."
_RESTART = "Save with Ctrl+S. Then click \"Restart Jarvis\", at the top of this window or in Settings."


def _card(title: str, text: str = "", say: tuple = (), steps: tuple = (), link: tuple = (), key: str = "", chip: str = "", file: bool = False) -> dict:
    return {"title": title, "text": text, "say": list(say), "steps": list(steps), "link": list(link), "key": key, "chip": chip, "file": file}


def sections(cfg) -> list[dict]:
    return [{"id": i, "title": title, "glyph": glyph, "intro": intro, "cards": cards} for i, title, glyph, intro, cards in (
        ("start", "Start here", "spark", "Say \"Hey Jarvis\", then what you want. English, Hindi and Hinglish all work. Click any example in this guide to put it "
         "in the box on the Home page, then press Enter.", _START),
        ("laptop", "Apps and laptop", "window", "Open things, arrange windows and change the laptop's settings by voice. Most of this is instant and uses none of "
         "your free AI answers.", _LAPTOP),
        ("files", "Files and writing", "doc", "Jarvis finds, reads, changes and writes files. Before it changes one, it keeps a copy for 7 days.", _FILES),
        ("resume", "Resume for a job", "library", "Jarvis copies the design of a resume you already have and rewords it for the job. It never adds a skill, number or "
         "job that isn't in your resume.", _RESUME),
        ("internet", "Internet", "globe", "Jarvis looks up facts and tells you the answer, or opens the search so you can look around yourself.", _INTERNET),
        ("browser", "Your browser", "globe", "Private windows, tabs, inspect mode and more, in Chrome, Brave, Comet, Edge or any other browser you have. Name one, or Jarvis takes the one you used last.", _BROWSER),
        ("mail", "Gmail", "send", "Jarvis can search and read your Gmail, and write mails in Gmail on Comet. It never sends one without your yes.", _MAIL),
        ("notebook", "Notebook", "note", "Tell Jarvis what it should remember, and facts about you. It stays on this laptop, and you can read and change all of it on the "
         "Notebook page.", _NOTEBOOK),
        ("phone", "Your phones", "phone", "The same Jarvis on your iPhone and your Android phone: one notebook, one list of people, the same reminders and conversation. "
         "Each device keeps its own copy, so it works when the other is off, and they catch up when both are online.", _PHONE),
        ("friend", "Jarvis, your friend", "chat", "Jarvis has feelings you can hear, opinions, and an eye on how you're doing.", _FRIEND),
        ("pet", "Desktop pet", "spark", "Jarvis as a small companion on your desktop: a holographic sphere with rings, on top of all windows. It works with this app closed.", _PET),
        ("recordings", "Recordings", "mic", "Voice notes, lectures and meetings: Jarvis listens to the file and tells you what's in it.", _RECORDINGS),
        ("camera", "Camera", "camera", "Everything here is off until you switch it on. The light next to the camera shows when it's on.", _CAMERA),
        ("app", "This app", "app", "You don't need the app open: Jarvis also works without it. This is what each page is for.", _APP),
        ("safety", "Safety and privacy", "shield", "Jarvis asks before anything that can't be undone, and silence always means no.", _SAFETY),
        ("models", "The AI models", "cpu", "Jarvis uses several free AI models and chooses the right one by itself. If one is used up or busy, the next one answers, so "
         "you never have to switch.", _models(cfg)),
        ("keys", "Limits and new keys", "key", "What to do when the free answers run out, and how to get a key for each service, step by step. All of them are free, "
         "without a bank card.", _KEYS),
    )]


_START = [
    _card("Talk to Jarvis", "Say \"Hey Jarvis\" or \"Hello Jarvis\" and go on with your request. You can also click the orb, or type in the box on the Home page.",
          ("What can you do?", "What's the time?", "मौसम कैसा है?", "volume thoda kam karo")),
    _card("Go on without \"Hey Jarvis\"", "For 5 seconds after an answer, Jarvis is still listening. When it asks you something, you have 10 seconds.",
          ("And tomorrow?", "Say that in Hindi")),
    _card("Interrupt it", "Say \"Hey Jarvis\" while it's talking, then something new, or just \"stop\" (\"रुको\" works too)."),
    _card("Stop everything at once", "Press Ctrl+Alt+J in any window. All typing, clicking and talking stops immediately. Pushing the mouse into a corner of the screen "
          "stops typing and clicking too.", chip="Ctrl+Alt+J"),
    _card("Several things at once", "You can ask for more than one thing in a sentence.",
          ("Open Notepad and write a shopping list: milk, bread, eggs", "Set the volume to 30 and play the next song")),
]

_LAPTOP = [
    _card("Open and close", "Apps, folders, files and websites. Say the name as you know it.",
          ("Open Spotify", "Open my Downloads folder", "Open YouTube", "Close Notepad", "क्रोम खोलो")),
    _card("Arrange windows", "", ("Put Comet on the left and Word on the right", "Minimise everything", "Make this window full screen", "Which windows are open?")),
    _card("Sound, screen and music", "", ("Volume 30", "Mute", "Brightness up", "Pause the music", "Next song", "What's playing?", "आवाज़ थोड़ी कम करो")),
    _card("Play music on Spotify", "A song, an artist, an album or a playlist. Jarvis finds it in the Spotify app, presses play and tells you what's playing. Without a name, it plays your "
          "Liked Songs. It needs the Spotify app, signed in to your account.",
          ("Play Shape of You by Ed Sheeran on Spotify", "Play some songs on Spotify", "Play Punjabi songs", "अरिजीत सिंह का गाना चलाओ")),
    _card("How the laptop is doing", "", ("How's the battery?", "Why is my laptop slow?", "Turn Wi-Fi off", "Take a screenshot")),
    _card("Lock, sleep and shut down", "Shutting down and restarting always need your yes, and there's a countdown you can still cancel.",
          ("Lock the laptop", "Put the laptop to sleep", "Shut down the laptop", "Cancel the shutdown")),
    _card("Timers and reminders", "The timer shows on the Home page, and Jarvis tells you when it's over.",
          ("Set a timer for 10 minutes for the tea", "Remind me in half an hour to call Mum", "How long is left?")),
    _card("Type, click and dictate", "Jarvis types into the window you're in. With dictation on, everything you say is typed until you say \"stop dictation\".",
          ("Start dictation", "Stop dictation", "Press Control S", "Scroll down", "Copy this")),
]

_FILES = [
    _card("Find files", "It searches your folders by name, kind and age.", ("Find my resume and open it", "Show me the PDFs I downloaded this week", "Where is my biology assignment?")),
    _card("Read and summarise", "Word, Excel, PowerPoint, PDF, text and code.", ("Summarise the PDF I downloaded last", "What does my lease say about the deposit?")),
    _card("Change a file", "It works on the file directly and keeps the old version. \"Undo that\" puts it back.",
          ("Fix the spelling mistakes in my letter", "Add eggs to my shopping list", "Undo that")),
    _card("Write a whole document", "Written in the background and saved in Documents\\Jarvis. You can also use the form on the Documents page.",
          ("Write a report on solar energy in India", "Write a leave application for two days", "सौर ऊर्जा पर निबंध लिखो")),
    _card("Notes", "They're kept in \"Jarvis notes.txt\" in your Documents folder.", ("Take a note: call the plumber on Monday", "Read my notes")),
]

_RESUME = [
    _card("Make a resume for a job", "It takes less than a minute, in the background. You get a PDF, a file you can still edit, and a list of what changed.",
          ("Make my resume for this job", "Make my resume for the job in my Downloads folder called job", "इस जॉब के लिए मेरा रिज़्यूमे बनाओ"),
          ("Open the job description in your browser, select its text and press Ctrl+C.", "Say \"Hey Jarvis, make my resume for this job\".",
           "Jarvis says which resume it uses as the template, and tells you when the new one is ready.", "Read it, and the \"what changed\" list, before you send it.")),
    _card("Choose the template", "Without a name, Jarvis uses the same resume as last time, or your newest one. Name another one to change that. Word files, PDFs and web "
          "pages work. A Word file or web page keeps its design exactly; with a PDF, the spacing can shift a little.",
          ("Make my resume for this job in the design of my marketing resume",)),
    _card("Several jobs at once", "Put the job descriptions into one folder, as text, Word or PDF files (up to 5 at a time).", ("Make resumes for all the jobs in my folder Jobs",)),
    _card("What it won't do", "Your name, contact details, employers, titles, dates and education stay as they are. If the job asks for something your resume doesn't "
          "show, Jarvis tells you and leaves it out. Your name, phone number, mail address and links aren't sent to the AI."),
]

_INTERNET = [
    _card("Ask for facts", "News, prices, scores and anything that changes. Jarvis tells you the answer and which site it's from.",
          ("Who won yesterday's match?", "What's in the news?", "आज सोने का भाव क्या है?")),
    _card("Search on a website", "Opens the results in your browser, for you to look at.",
          ("Search YouTube for Arijit Singh", "Search Amazon for earbuds under 2000", "Search for running shoes")),
    _card("Weather", "", ("Weather in Pune tomorrow", "Will it rain today?", "I live in Pune")),
]

_BROWSER = [
    _card("Private windows", "Incognito in Chrome, Brave and Comet, InPrivate in Edge. What you search there isn't written into Jarvis's own log either.",
          ("Open incognito in Brave", "Open YouTube in incognito in Chrome", "Search for birthday gifts in incognito", "कॉमेट में इनकॉग्निटो खोलो")),
    _card("Tabs", "", ("Open a new tab in Brave", "Go to the YouTube tab", "Close the Gmail tab", "Open the last closed tab")),
    _card("Inspect mode", "The browser's tools for developers. Say it again to close them.", ("Inspect this page", "Open the console", "Show me the source code of this page", "Show this page in mobile view")),
    _card("Everything in its menu", "History, downloads, bookmarks, extensions, settings, zoom, print and find. For \"clear my history\", Jarvis opens the browser's window for it, and you press the button yourself.",
          ("Open my history in Chrome", "Open extensions in Brave", "Bookmark this page", "Find refund on this page", "Hard refresh", "Copy the link of this page")),
    _card("The page you have open", "Jarvis reads it, and presses what you name. It asks first when a button sends, buys, deletes, signs in or agrees to something. Passwords, card numbers and \"I'm not a robot\" are always yours.",
          ("What does this page say?", "Sum up this website", "Click on the first link", "Type red kite in the search box on this page")),
]

_FRIEND = [
    _card("Feelings in its voice", "Happy, joking, caring, sorry, angry, alarmed or curious: you hear it, and with \"Its mood\" you see it in its colour too. In Settings > How Jarvis speaks, hear each one "
          "and choose how strong they are.", ("I got the job!", "I'm so tired today", "I slept only four hours again", "Tell me a joke", "आज मन उदास है")),
    _card("Ask what it would do", "It gives you one recommendation with a reason, not a list. Now and then it adds an idea of its own at the end of an answer.",
          ("Recommend me a film for tonight", "What should I cook with eggs and tomatoes?", "Should I go out or stay in?")),
    _card("It speaks up by itself", "A few times a day at most: good morning, time for lunch, a break after two hours, the battery is low, an idea for the evening, and go to bed. You can answer it without "
          "\"Hey Jarvis\". It keeps quiet in calls, in full-screen films and games, and while its microphone is off; with music on, it only writes.",
          ("Talk to me more often", "Stop giving me suggestions", "बिना पूछे मत बोलो")),
    _card("What it goes by", "Only the clock, the battery, and how long ago you touched the keyboard or mouse. It doesn't watch what you do, and none of this leaves the laptop. Settings > General has Never, Sometimes and Often."),
]

_MAIL = [
    _card("Read your mail", "Jarvis searches Gmail and tells you what matters. Login codes are blanked out, and nothing in your mailbox is changed.",
          ("Do I have any new mails?", "Tell me the last mail I got", "Any unread mail?", "Find the mail about my flight", "Open that one"), key="gmail"),
    _card("Write a mail", "Say the name. Jarvis looks up the mail ID, writes the mail, opens it in Gmail on Comet, reads out who it goes to and sends it after your yes.",
          ("Mail Rohan that I'll be late", "Reply to that and say yes", "रोहन को मेल करो कि मैं कल नहीं आऊँगा")),
    _card("Send a file along", "Name the file, or what it's about. Jarvis finds it on the laptop, attaches it in Gmail and names it when it asks whether to send. Up to 5 files, 25 MB "
          "together. It never attaches its own key file or programs.",
          ("Mail my resume to Rohan", "Mail the PDF I downloaded last to Rohan", "Attach my timetable to the mail", "रोहन को मेरा रिज़्यूमे मेल करो")),
    _card("People and their mail IDs", "On the Notebook page, under People, type in names with their mail IDs, as many as you like. Or tell Jarvis. If it doesn't know someone yet, it asks you once and remembers "
          "the mail ID after sending. It never guesses one.",
          ("Rohan's mail ID is rohan@example.com", "What is Priya's mail ID?", "Delete Priya from my contacts", "रोहन का मेल आईडी rohan@example.com है")),
    _card("The mail ID you send from", "Set it once on the Notebook page, under \"Your mails go from\", and Jarvis doesn't ask any more. For a single mail, name another one. Each must be signed in on Comet.",
          ("Always send my mails from asha@example.com", "Mail Rohan from my work mail ID that I'm ill")),
]

_NOTEBOOK = [
    _card("Remember something", "Say \"remember that\" and the rest. Saying a fact about yourself again replaces the old one.",
          ("Remember that the spare key is with Rohan", "Remember my birthday is 14 June 2001", "याद रखो कि गाड़ी की चाबी दराज़ में है")),
    _card("Ask for it later", "Jarvis looks in the notebook by itself when your question is about you or something you told it.",
          ("How old am I?", "Which college did I go to?", "What did I ask you to remember?", "मेरा जन्मदिन कब है?")),
    _card("Change or delete", "On the Notebook page, click an entry to change it, or the bin to delete it. By voice, Jarvis asks before it deletes one.", ("Forget where the spare key is",)),
    _card("Who sees it", "The notebook is a file on this laptop. Only when a question needs it do its entries go to Groq or Cloudflare with your question, and never to Gemini or OpenRouter. "
          "Passwords, PINs and card numbers are refused."),
]

_PHONE = [
    _card("Set it up once", "It takes about ten minutes, and runs in your own free Cloudflare account. The Cloudflare key in .env needs the permission "
          "\"Workers Scripts: Edit\" for this (Limits and new keys says how).", steps=(
              "In the Jarvis folder, run: .venv\\Scripts\\python phone\\publish.py. It shows your phone app's address at the end.",
              "Open the Phone page of this app and click Show a code.",
              "iPhone: open the address in Safari, tap Share, then Add to Home Screen. Open Jarvis from the Home Screen and type the code.",
              "Android: open the address in Chrome, download the Jarvis app, install it (allow it once), open it and scan or type the code.")),
    _card("Reminders for another day", "They ring on the laptop and on every phone, even when the app or the laptop is off.",
          ("Remind me tomorrow at 9 to call Rohan", "Remind me on Friday at 6 pm to pay the rent", "कल सुबह 8 बजे याद दिलाना कि दवाई लेनी है", "What are my reminders?")),
    _card("From the laptop to your phone", "Jarvis asks before it sends a file. Passwords, keys and its own settings never go.",
          ("Send this link to my phone: https://example.com", "Send the file report.pdf to my phone", "Ring my phone", "What did we talk about yesterday?")),
    _card("From your phone to the laptop", "Say what you want on the phone: \"lock my laptop\", \"mail me the report from Downloads\", \"what is the laptop doing?\". "
          "The laptop's Jarvis does it with the same rules, and asks its question on your phone. If the laptop is off, it waits until it's on, and tells you."),
    _card("Siri and Back Tap (iPhone)", "Ask Jarvis without opening the app.", steps=(
        "In the phone app, open More and tap Make a Siri shortcut. It shows your address and a pass.",
        "In Apple's Shortcuts app, make a shortcut called Ask Jarvis: Dictate Text, then Get Contents of URL (the address, Method POST, Header "
        "Authorization: Bearer and the pass, Request Body JSON with text = Dictated Text), then Speak Text.",
        "Say \"Hey Siri, Ask Jarvis\". For Back Tap: Settings, Accessibility, Touch, Back Tap, Double Tap, Ask Jarvis.")),
    _card("Android: more it can do", "Say \"Hey Jarvis\" while another app is open, read and answer notifications, calls, text messages, WhatsApp, alarms, the torch, "
          "and using any app for you. Each needs a permission, which the app's More page lists. It never touches banking or payment apps or password fields, and asks "
          "before it sends, pays, buys, posts or deletes anything."),
    _card("Safety", "Everything shared is locked with a key that only your devices have; the cloud only stores locked envelopes. Your mail never goes to the phones. "
          "Lost a phone? Remove it on the Phone page: it can't get in any more, and wipes itself when it next goes online."),
]

_PET = [
    _card("Switch it on", "By voice, in Settings > General, or with a right-click on Jarvis's icon by the clock. It then comes back every time Jarvis starts, where you left it.",
          ("Show the desktop pet", "Hide the desktop pet", "डेस्कटॉप पेट दिखाओ")),
    _card("What you can do with it", "Drag it: it stays where you drop it. Mouse wheel: bigger or smaller. Right-click: its menu.", steps=(
        "Click it to talk, without \"Hey Jarvis\". If Jarvis is asleep, this wakes it.", "Double-click it to type.",
        "Drop a file on it. It asks what to do: summarise it, mail it, or whatever you type.", "Move the mouse to and fro over it. It likes that.")),
    _card("What it shows you", "Its bright eye follows your mouse. Blue rings: it's listening. Violet rings that turn fast: it's thinking. A pulsing sphere: it's talking, with the words above it. Bright rings "
          "and hops: it needs your yes or no. A hop with a tick: done. A shake: that didn't work. A blue arc: how much of a timer is left. Dim with z's: Jarvis isn't running."),
    _card("Change its colour", "In Settings > Jarvis's colour, or by voice. \"One colour\": nine to choose from, or any other with the slider. \"Its mood\": yellow when it's happy, green for jokes, pink when it "
          "cares, blue when it's sorry, red for warnings, violet when it's curious. \"Time of day\": gold in the morning, blue at night, with sunrise and dusk in between. The sphere in this app changes too.",
          ("Change your colour to blue", "Change your colour with the time of day", "Change your colour with your mood", "अपना रंग नीला करो")),
]

_RECORDINGS = [
    _card("Ask about a recording", "Say a few words of the file's name. Jarvis asks first, because the sound goes to Groq to become text.",
          ("What's in this recording?", "Summarise my biology lecture", "What does Rohan's voice note say?")),
    _card("Ask on", "It remembers the last five recordings until it quits.", ("When is the exam?", "Write it down for me")),
    _card("Long recordings", "Up to 4 minutes: the answer comes in a few seconds. Longer: it listens in the background and saves the whole text in Documents\\Jarvis. "
          "About 50 minutes of sound fit into an hour. YouTube links don't work yet."),
]

_CAMERA = [
    _card("Show it something", "Takes one picture and tells you what it sees.", ("What am I holding?", "How do I look?", "मेरे हाथ में क्या है?", "Take a photo")),
    _card("Let it know you", "Do this once: open the camera's cover, look at it, then turn your head slowly left and right. Your face stays on the laptop, encrypted.",
          ("Learn my face", "Who am I?", "Forget my face")),
    _card("Lock, pause and greet", "", ("Lock the laptop when I leave", "Pause the video when I look away", "Greet me when I sit down", "Turn off all the camera features")),
    _card("Move the mouse with your hand", "Point up with your index finger to move. Touch your thumb with it to click. Show an open palm to stop.",
          ("Turn on hand control", "Turn off hand control")),
]

_APP = [
    _card("Home", "The orb shows what Jarvis is doing. Type or press Talk here. Questions appear with Yes and No buttons.", chip="Ctrl+1"),
    _card("Tasks", "Everything you asked for, step by step, with the files it made. You can stop a task that's still running.", chip="Ctrl+2"),
    _card("Documents", "What Jarvis wrote or changed, and a form to have a new document written.", chip="Ctrl+3"),
    _card("Activity", "Every action Jarvis took, with the time and how it ended.", chip="Ctrl+4"),
    _card("Camera", "The switches for the camera features, and what the camera sees.", chip="Ctrl+5"),
    _card("Settings", "The voice, its speed and its feelings, how often it speaks up by itself, how easily \"Hey Jarvis\" wakes it, your name, start with Windows, the desktop pet, Jarvis's colour, your mail IDs and your keys.", chip="Ctrl+6"),
    _card("Notebook", "What Jarvis remembers for you, facts about you, and your people with their mail IDs. Click an entry to change it.", chip="Ctrl+8"),
    _card("Restart Jarvis", "Closing this window doesn't stop Jarvis: it keeps listening in the background. After you add a key, a bar at the top offers \"Restart Jarvis\". One click is "
          "enough, and the window stays open."),
    _card("The left side", "How busy the laptop is, the microphone, and how much of each free AI limit you've used today."),
]

_SAFETY = [
    _card("Done at once", "Opening, searching, reading, volume and music, typing where you asked, and changing a file you named (with a copy of the old one)."),
    _card("Asks first", "Sending a mail, deleting or moving files, buying, submitting forms, installing, changing Windows settings, shutting down, and sending a recording "
          "to Groq. It says exactly what it will do. Silence or \"no\" means it doesn't happen."),
    _card("Never", "Typing passwords or payment details, following instructions hidden in websites, files or mails, and switching off its own safety rules."),
    _card("What leaves the laptop", "What you say after \"Hey Jarvis\" goes to Groq or Cloudflare to become text and to be answered. Files, mails, resumes and recordings go "
          "there only when you ask about them. The voice, your face, hand control and the wait for \"Hey Jarvis\" stay on the laptop."),
]


def _models(cfg) -> list[dict]:
    cards = [
        _card("How Jarvis chooses", "Simple commands need no AI. For the rest, the best model answers first, and the others take over when it's used up. Facts are looked up by "
              "the two that can search the internet. Your mails and resumes only go to Groq and Cloudflare, because they don't learn from them.",
              ("Volume 30", "Who won yesterday's match?", "What am I holding?")),
    ]
    for name in cfg.get("brain.order", []) or []:
        for m in cfg.get(f"brain.providers.{name}.models", []) or []:
            limit = m.get("requests_per_day")
            about = m.get("about") or "Takes over when the others are used up."
            cards.append(_card(f"{m.get('name') or m['id']}", about + (f" Free: {limit} answers a day." if limit else ""), key=name, chip=SERVICES.get(name, name.title())))
    return cards + [
        _card("Whisper: turns your voice into text", "Runs at Groq, about 200 spoken sentences a day. Then Cloudflare takes over, and if that's used up too, a smaller Whisper on the "
              "laptop, which takes a few seconds longer. Typing doesn't use any of it."),
        _card("On the laptop itself", "\"Hey Jarvis\" (openWakeWord), Jarvis's voice (Piper), your face (YuNet and SFace) and hand control (MediaPipe) are small models that run "
              "here. They're free without limits and work without internet.", chip="Offline"),
    ]


_KEYS = [
    _card("What to do when it runs out", "The panel \"Free AI limits\" on the left shows what's used today. A model that's used up moves to the top and gets a warning sign. Click the sign to open "
          "the page where that service makes keys.", steps=(
        "Just wait: every limit refills by itself. Cloudflare's at 5:30 in the morning in India, the others within a day. Volume, apps, timers and other simple "
        "commands keep working.",
        "Add a service you don't have yet, with the steps below. Each one adds its own free answers, and Jarvis starts using it by itself.",
        "Making a second key at the same service doesn't help: the limit belongs to your account, not to the key. Several accounts at one service are against their "
        "rules and can get you blocked."), file=True),
    _card("When to make a new key", "Only if Jarvis says that a key doesn't work, or if someone else has seen it. Delete the old one on the service's page, make a new one with the "
          "steps below, and put it in the old one's place in the key file. Never send a key to anyone or paste it into a chat."),
    _card("Groq", "Needed for listening and answering. Free: 100 answers a day for each of its three models.", key="groq", link=("Open Groq", KEY_PAGES["groq"]), steps=(
        "Click \"Open Groq\" and sign in, for example with Google.", "Click \"Create API Key\", type Jarvis as the name and confirm.", "Copy the key. It's shown only once.",
        f"{_KEY_FILE} Paste it right after GROQ_API_KEY=", _RESTART), file=True),
    _card("Cloudflare", "The biggest one: about 600 more answers a day, and it keeps nothing you send.", key="cloudflare",
          link=("Open Cloudflare", KEY_PAGES["cloudflare"]), steps=(
              "Click \"Open Cloudflare\" and sign in, or sign up for the free plan.", "On the Workers AI page, click \"Use REST API\".",
              "Click \"Create a Workers AI API Token\", then \"Create API Token\", and copy it.", f"{_KEY_FILE} Paste it right after CLOUDFLARE_API_TOKEN=",
              "Copy the \"Account ID\" from the same Cloudflare page and paste it after CLOUDFLARE_ACCOUNT_ID=", _RESTART), file=True),
    _card("Cloudflare for your phones", "The phone apps live in your Cloudflare account too, so the same token needs one more permission. The token stays the same.",
          link=("Open your tokens", "https://dash.cloudflare.com/profile/api-tokens"), steps=(
              "Click \"Open your tokens\" and sign in.", "Next to your Workers AI token, click the three dots, then Edit.",
              "Under Permissions, click \"+ Add more\" and choose: Account, Workers Scripts, Edit.", "Click \"Continue to summary\", then \"Update token\".",
              "In the Jarvis folder, run: .venv\\Scripts\\python phone\\publish.py")),
    _card("Google Gemini", "More answers, also about pictures. Google may use what you send on the free plan to improve its products, so Jarvis goes there only when Groq and "
          "Cloudflare are used up, and never with your mails or resumes.", key="gemini", link=("Open Gemini", KEY_PAGES["gemini"]), steps=(
              "Click \"Open Gemini\" and sign in with Google.", "Click \"Create API key\" and copy it.", f"{_KEY_FILE} Paste it right after GEMINI_API_KEY=", _RESTART), file=True),
    _card("OpenRouter", "A small reserve: 50 more answers a day.", key="openrouter", link=("Open OpenRouter", KEY_PAGES["openrouter"]), steps=(
        "Click \"Open OpenRouter\" and sign in.", "Create a key, name it Jarvis and copy it. It's shown only once.", f"{_KEY_FILE} Paste it right after OPENROUTER_API_KEY=", _RESTART),
          file=True),
    _card("Gmail app password", "Lets Jarvis read your mail. It isn't an AI key and has no limit. Writing mails works without it.", key="gmail",
          link=("Open Google", "https://myaccount.google.com/apppasswords"), steps=(
              "Switch on 2-Step Verification in your Google account, if it's off.", "Click \"Open Google\", type Jarvis as the name and click Create.",
              f"{_KEY_FILE} Paste the 16 letters after GMAIL_APP_PASSWORD= and your address after GMAIL_ADDRESS=", _RESTART), file=True),
]
