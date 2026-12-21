# Jarvis

A personal assistant for this Windows laptop. Say "Hey Jarvis" (or "Hello Jarvis") and ask in English, Hindi or
Hinglish. It answers out loud in a calm female voice and can work the laptop: open apps, files and websites, type,
change the volume and brightness, set timers, find and edit files, write whole documents, look things up on the
internet, listen to recordings, read and write your Gmail, and remember things for you.

It runs quietly in the background, with an icon by the clock. The app, a window with Jarvis's orb, your
conversation, tasks, documents and settings, is there when you want it. You never need it to talk to Jarvis.

The thinking is done by free cloud AI services. No language model runs on the laptop, only small models for speech
(wake word, voices, and a backup speech-to-text) and for the camera (faces and hands).

**Where it is now:** Phases 1 to 4, and since 2026-12-20 internet answers, recordings, Gmail, resumes, Spotify, the
notebook and the desktop pet. The full plan is in [REQUIREMENTS.md](REQUIREMENTS.md).

## Start it

- **Start menu > Jarvis** opens the app. The app starts Jarvis too, if it isn't running yet.
- **Without the app:** `.venv\Scripts\pythonw main.py --background`. Jarvis starts silently, shows a notification
  when it's ready, and waits for "Hey Jarvis".
- **Always ready:** in the app, Settings > General > "Start Jarvis when I sign in to Windows". It costs about
  0.3 % of the processor and 350 MB of memory while it waits.
- **The icon by the clock:** click it to open the app, right-click to pause listening, switch the camera features,
  stop what Jarvis is doing, or quit. Windows 11 may hide new icons under the **^** arrow; drag it onto the taskbar
  to keep it in sight.
- Closing the app leaves Jarvis listening. To quit Jarvis itself, use the icon's menu or Settings > "Quit Jarvis".
- After a new key or a change to Jarvis, Jarvis itself has to start again, not only the window. The app notices and offers
  "Restart Jarvis" at the top.

For testing there are console versions:

| Command | What it does |
|---|---|
| `.venv\Scripts\python main.py` | Talk to Jarvis, with what it hears and says printed in the window |
| `.venv\Scripts\python main.py --text` | Type instead (`--speak` also says the answers aloud) |
| `.venv\Scripts\python main.py --debug` | Talk, and show the log in the window |

## Things to try

Say them after "Hey Jarvis", or type them in the app.

| Try | What happens |
|---|---|
| "What's the time?" · "How's the battery?" · "Volume 30" · "Brightness up" · "Pause the music" · "Next song" | Done at once, without the AI |
| "Play Shape of You by Ed Sheeran on Spotify" · "Play some songs" · "Arijit Singh ke gaane chalao" | Finds it in the Spotify app, presses play and tells you what's playing. Without a name: your Liked Songs |
| "Set a timer for 10 minutes for the tea" | The timer shows in the app; Jarvis tells you when it rings |
| "Open Notepad and write a shopping list: milk, bread, eggs" | Opens it and types |
| "Find my resume and open it" | Searches your folders with Windows Search |
| "Who won yesterday's match?" · "What's in the news?" · "आज सोने का भाव क्या है?" | Looks it up on the internet, tells you the answer and which site it's from |
| "Search for running shoes" · "Search YouTube for Arijit Singh" | Opens the results in your browser, for you to look at |
| "Weather in Pune tomorrow" | Answers |
| "Do I have any new mails?" · "Tell me the last mail I got" · "Any unread mail?" · "Find the mail about my flight" · "Open that one" | Searches your Gmail and tells you what matters. See "Your Gmail" below. |
| "Mail Rohan that I'll be late" | Looks up Rohan's mail ID, writes the mail, opens it in Gmail in Comet, and sends it after your yes |
| "Open incognito in Brave" · "Inspect this page" · "Go to the YouTube tab" · "What does this page say?" | See "Your browser" below |
| "Recommend me a film for tonight" · "I'm so tired today" · "Talk to me more often" | See "Jarvis as a friend" below |
| "Mail my resume to Rohan" · "Attach my timetable to the mail" | Finds the file, attaches it in Gmail, and names it when it asks whether to send |
| "Remember that the spare key is with Rohan" · "Who has my spare key?" · "How old am I?" | Writes it into the notebook · looks there. See "The notebook" below. |
| "Show the desktop pet" · "Hide the pet" | Jarvis on your desktop, as a sphere with rings. See "The desktop pet" below. |
| "Change your colour to blue" · "Change your colour with the time of day" · "... with your mood" | See "Jarvis's colour" below |
| "Summarise my biology lecture" · "What does Rohan's voice note say?" | Listens to the recording, after your yes, and tells you. See "Recordings" below. |
| "Write a report on solar energy in India" | Written in the background (about a page in under a minute); the Tasks page shows the progress, and the file goes to Documents\Jarvis |
| "Make my resume for this job" (copy the job description first) | Makes a new resume in the design of the one you have, reworded for that job. See "Resumes" below. |
| "Fix the spelling mistakes in my letter" · "Undo that" | Copies the file to `data\backups` first, then changes it · puts the old version back |
| "Take a note: call the plumber on Monday" | Adds it to "Jarvis notes.txt" in your Documents folder |
| "Start dictation" … "Stop dictation" | Types what you say into the window you're in |
| "Open your app" · "Close your app" | Shows or hides the app |
| "मौसम कैसा है?" · "आवाज़ थोड़ी कम करो" | Hindi and Hinglish work the same way |

- **Follow up** within 5 seconds of an answer without "Hey Jarvis": "And tomorrow?"
- **Interrupt:** say "Hey Jarvis" while it talks, then something new, or "stop" ("रुको" works too).
- **Ctrl+Alt+J** stops all typing, clicking and speech at once, from any window. So does pushing the mouse into a
  corner of the screen while Jarvis is typing or clicking.

## Jarvis as a friend

**You hear how it feels.** Happy, joking, caring, sorry, angry, alarmed or curious. The AI names the feeling of each answer, and the laptop changes the voice accordingly: how high, how lively, how fast,
how loud, how sharp or soft. It works with every voice, in English and Hindi, costs no AI answers and takes a fraction of a second. Settings > How Jarvis speaks has a button to hear each one, and
a slider from "always calm" to "like on a stage". With Settings > Jarvis's colour > Its mood, you see it too.

**It has opinions.** Ask for a recommendation and you get one, with a reason. Now and then it adds an idea of its own at the end of an answer.

**It speaks up by itself**, a few times a day at most:

| When | What about |
|---|---|
| You sit down in the morning | Good morning |
| You've been at the laptop for two hours without five minutes' break | A break |
| Early afternoon, after a long morning | Have you eaten? |
| In the evening | An idea: music, a film, how your day was |
| Midnight · two o'clock and still there | Get some sleep · the same, and cross with you |
| The battery is down to 18 % | Plug me in |

You can answer it without "Hey Jarvis". It goes by the clock, the battery and how long ago you touched the keyboard or the mouse, and by nothing else; none of that leaves the laptop. It keeps quiet in a
call, in front of a full-screen film, game or presentation, while its microphone is off, and when nobody is there. With music on, it only writes.
**Never, Sometimes or Often:** Settings > General, or "talk to me more often", "stop giving me suggestions".

## Your browser

Name the browser (Chrome, Brave, Comet, Edge, Firefox, Opera, Vivaldi), or Jarvis takes the one you used last.

| Say | What happens |
|---|---|
| "Open incognito in Brave" · "कॉमेट में इनकॉग्निटो खोलो" · "Open YouTube in incognito" · "Search for birthday gifts in incognito" | A private window (InPrivate in Edge). What you search there isn't written into Jarvis's log |
| "Open YouTube in Chrome" · "Open a new Brave window" · "New tab" | Opens it there |
| "Go to the YouTube tab" · "Close the Gmail tab" · "Open the last closed tab" | Finds the tab by its title, in all windows |
| "Inspect this page" · "Open the console" · "Show me the source code" · "Show this page in mobile view" | The developer tools. "Inspect" again closes them |
| "Open my history" · downloads, bookmarks, extensions, settings · "Find refund on this page" · "Zoom in" · "Print this page" · "Hard refresh" · "Copy the link" | Done in the browser |
| "Clear my browsing history" | Opens the browser's window for it. You choose, and press the button yourself |
| "What does this page say?" · "Sum up this website" | Reads the page in front and tells you. The text goes to Groq or Cloudflare, never to Gemini or OpenRouter |
| "Click on Price list" · "Type red kite in the search box on this page" | Presses or fills in what you name |

It asks before it presses anything that sends, buys, deletes, signs in or agrees to something, and whenever the idea to press it came from a page and not from you. It never fills in passwords, card
numbers or codes, and never ticks "I'm not a robot". It works through the browser's own shortcuts and Windows' accessibility, so nothing is installed in your browsers.

## Your Gmail

### People and their mail IDs

The app's Notebook page (Ctrl+8) has a list of people with their mail IDs, as long as you like. Type them in there, or say "Rohan's mail ID is rohan@example.com". After that, the name is enough:
"mail Rohan that I'll be late". Two Rohans? Jarvis asks which one. Somebody new? It asks you for the mail ID once, and remembers it when the mail has been sent.

**The mail ID you send from** is above that list: "Your mails go from". Set it once, and Jarvis doesn't ask any more. Leave it empty, and it asks each time. For a single mail, say another one:
"mail Rohan from my work mail ID that I'm ill". Each must be signed in in Comet.

Both are only on this laptop (`data\people.json`, `data\settings.json`). The AI gets to see a mail ID only when you ask about it, and the one a mail goes to once it's written.

### Writing mails

"Mail Rohan that I'll be late" · "Reply to that and say yes" · "रोहन को मेल करो कि मैं कल नहीं आऊँगा"

1. Jarvis writes the mail and opens it in Gmail in Comet, so you can read it.
2. Only if you haven't set the mail ID you send from: it asks which one. Say "the first one", "my work one" or the address.
3. It reads out who it goes to, from which mail ID and about what, and sends it only if you say yes. Silence means no: the mail stays in Gmail, and
   "send it" works later, also after you've changed something in it.

It never guesses an address: it uses the one in your list, one you say or type, or one from a mail you asked about. Otherwise it asks you. Writing needs no app password.
A reply is a new mail with "Re:" in the subject.

**Files:** "mail my resume to Rohan", "attach the PDF I downloaded last". Jarvis finds the file, attaches it in Gmail, and waits until Gmail has
it. The question before sending names every file that is in the mail, also ones you added yourself. Up to 5 files and 25 MB together. If a
mail says "see attached" and there's no file, Jarvis asks which one. It never attaches its own key file, other key files or programs.
While it attaches, the Comet window comes to the front for a few seconds.

### Reading mails

Jarvis can search and read your mail, and tell you what's in it: "Summarise today's mails", "What does Rohan want?", "When is my
flight?", "मेरा आख़िरी मेल सुनाओ". It can't delete or move a mail, and the mails it reads stay unread.

Connect it once:

1. [Turn on 2-Step Verification](https://myaccount.google.com/signinoptions/twosv) for your Google account, if it isn't on yet.
2. Create an [app password](https://myaccount.google.com/apppasswords): type a name, such as Jarvis, and click Create. Google shows 16 letters, once.
3. In the app, Settings > "Open the key file". Put your address after `GMAIL_ADDRESS=` and the 16 letters after `GMAIL_APP_PASSWORD=`, and save.
4. Quit Jarvis (Settings > "Quit Jarvis") and start it again. To check: `.venv\Scripts\python doctor.py --mail`.

Good to know:

- An app password opens your whole mailbox, so treat it like a password. It only sits in `.env` on this laptop. Jarvis itself opens the
  mailbox for reading only. Delete the app password on Google's page and the access ends at once; changing your Google password does the same.
- The mails you ask about go to Groq or Cloudflare to be understood, and never to Gemini or OpenRouter, whose free plans may learn from them.
  That holds for the whole conversation, until the mail has dropped out of it (after ten quiet minutes at most).
- Login codes, passwords and card numbers are blanked out first, and links are reduced to the name of the site. To see a code, say "open that mail".
- Anyone can send you a mail, so nothing in one counts as an order. If a mail says "open this page", Jarvis asks you first.
- It reads the text of mails and the names of attachments, not the attachments themselves.

## Resumes

Copy a job description (select it, Ctrl+C) and say "make my resume for this job". In under a minute there is a new resume in
`Documents\Jarvis\Resumes`: a PDF, a file you can still change, and a list of what changed.

- **The design stays.** Jarvis copies your resume and only replaces words in it. It takes the one you name, else the one you used last
  time, else your newest, and says which. Word files and web pages (`.html`) come out exactly the same. A PDF is first turned into a
  Word file by Microsoft Word on this laptop, so its spacing can shift a little. If the Word file or web page that a PDF was made
  from is still in the same folder, Jarvis uses that instead.
- **Nothing is made up.** Names, employers, job titles, dates and education can't be changed. A new line that mentions a number, a skill
  or a name which isn't in that part of your resume is thrown away, and a second look by the AI removes lines that claim too much.
  What the job asks for and your resume doesn't show is told to you. Still read it before you send it.
- **Several jobs:** put the descriptions into one folder (text, Word or PDF, up to 5) and say "make resumes for the jobs in my folder ...".
- **What leaves the laptop:** the resume's text and the job description go to Groq or Cloudflare, without your name, phone number, mail
  address and links.

## Recordings

Jarvis can tell you what is said in a sound or video file on this laptop: voice notes, lectures, meetings, interviews.
Say a few words of the file's name, or "what's in this recording?" for the newest one.

- **It asks first**, with the name and the length, because the sound goes to Groq to become text.
- **Up to 4 minutes:** you get the answer in a few seconds. **Longer:** it listens in the background (the Tasks page
  shows how far it is), tells you when it's done, and saves the whole text with the times in `Documents\Jarvis`.
- **Ask on:** "When is the exam?", "What did she say about the budget?" It remembers the last five recordings until
  it quits, so this needs no new yes and nothing is sent to Groq's speech service again.
- **"Write it down for me"** also saves the text of a short one.
- **How much fits:** about 50 minutes of recordings an hour, and 3 hours 40 minutes a day. The rest of a longer one
  waits until the free limit refills. Jarvis tells you when that happens.
- **"Don't send it anywhere":** then the laptop turns the sound into text itself. That takes a bit longer than the
  recording lasts, with the processor busy all the time, so it's only for short ones. The text still goes to the AI for
  the answer.
- It hears words, not music, and can make mistakes with names and mumbling. Links to YouTube and the like don't work yet.

## The camera

Everything here is off until you switch it on: by voice, on the app's Camera page (Ctrl+5), or with a right-click on
the icon by the clock. The light next to the camera shows when it's on.

**Do this once:** slide the camera's little cover open and say "Hey Jarvis, learn my face". Look at the camera, then
turn your head slowly to the left and to the right. It takes about ten seconds.
(`.venv\Scripts\python scripts\learn_face.py` does the same without talking.)

| Try | What happens |
|---|---|
| "What am I holding?" · "How do I look?" · "मेरे हाथ में क्या है?" | Takes one picture and tells you what it sees. Ask on: "And what does the label say?" |
| "Take a photo" | Saves it in your Pictures folder, under Jarvis |
| "Can you see me?" · "Who am I?" · "मैं कौन हूँ?" | Recognises you, on the laptop itself |
| "Turn on hand control" · "हैंड कंट्रोल चालू करो" | Point up with your index finger to move the mouse. To click, touch your thumb with it, keeping the other fingers curled in. Show an open palm to stop. It also ends when it hasn't seen a hand for a minute and a half. |
| "Lock the laptop when I leave" | Locks Windows when you haven't touched anything and it hasn't seen anyone for 60 seconds (you can change that on the Camera page). It warns you 8 seconds before. |
| "Pause the video when I look away" | Pauses after 3 seconds, and goes on when you look back |
| "Greet me when I sit down" | Says hello when you've been away for two minutes or more. It has to know your face. |
| "Turn off all the camera features" | The camera stays off, unless you ask Jarvis to look at something |

- **It uses the camera as little as possible.** While you type or use the mouse, you're obviously there, so the camera
  stays off. Only when nothing has been touched for a while does Jarvis take a glance, usually for under a second.
  That costs next to no processor time. Hand control needs the most, 2-3 % of the processor, and only while it's on.
- **It never locks you out by mistake:** if the cover is closed, the room is dark or a video call has the camera, it
  can't tell, so it doesn't lock.
- **It can't be used to get in.** Recognising you only decides about the hello. It never unlocks anything, and a good
  photo of you might fool it.
- **On the lock screen** Jarvis still answers, so you can change the volume or ask for the time, the weather or a timer.
  It won't open, read, write or look at anything until you unlock the laptop, and it forgets the conversation.

## The notebook

"Remember that the spare key is with Rohan" · "Remember my birthday is 14 June 2001" · "याद रखो कि ..." · "What do you know about me?" · "Forget my college"

The app's Notebook page (Ctrl+8) shows all of it: facts about you and everything else on the left, your people and their mail IDs on the right. Click an entry to change it.

- A fact about you replaces the old one. From your birthday, Jarvis works out how old you are. Your name signs your mails.
- **Only on this laptop:** it's `data\notebook.json`. The AI is told which kinds of facts there are ("Name, Birthday"), not what they say. When a question
  needs the notebook, its entries go to Groq or Cloudflare with that question, and never to Gemini or OpenRouter.
- The first name in Settings > "What should Jarvis call you?" is different: it goes along with every question, so that Jarvis can use it.
- Passwords, PINs and card numbers are refused. "Forget ..." asks before it deletes.

## The desktop pet

A holographic sphere that turns in 3D, with rings revolving around it, on top of all your windows, where you put it. Switch it on with "show the desktop pet", in Settings > General, or with a
right-click on the icon by the clock. It comes back whenever Jarvis starts. It works without the app.

| You | The pet |
|---|---|
| Click | Listens, without "Hey Jarvis". If Jarvis isn't running, it wakes it |
| Double-click | Opens a small box to type in |
| Drop a file on it | Swallows it and asks what to do: Summarise, Mail it, or what you type. With a recording: "What's said in it?" |
| Drop text on it | Puts it into the box |
| Drag · mouse wheel | Moves and stays there · gets bigger or smaller |
| Right-click | Its menu: talk, type, stop, pause listening, show what Jarvis says, open the app, size, hide |
| Stroke it with the mouse | It likes that |

| It shows | Meaning |
|---|---|
| Its eye follows your mouse | It's there. After three quiet minutes it dozes |
| Blue rings | Listening. Its outer parts move with your voice |
| Violet rings, turning fast | Thinking or working |
| Pulsing, with a speech bubble | Talking |
| Bright rings, hopping, Yes and No | It needs your answer |
| A hop and a green tick · a shake and a red cross | Done · that didn't work |
| A blue arc | How much of a timer is left |
| Dim, with a crossed-out microphone · dim, with z's | Listening is paused · Jarvis isn't running |

It never takes the keyboard from the window you work in, except for its box to type in. It costs about 0.9 % of the processor, 1.5 to 2 % while
it listens, thinks or talks, and 110 MB of memory. Full-screen games and videos may cover it, or be covered by it; hide it with its menu.

## Jarvis's colour

Settings > Jarvis's colour, or by voice. It's the colour of the sphere in the app and of the desktop pet.

- **One colour:** nine to choose from, or any other with the slider. "Change your colour to purple", "अपना रंग नीला करो".
- **Its mood:** the colour shows how an answer feels: yellow for happy, green for joking, pink for caring, blue for sorry, red for a warning, violet for
  curious. Otherwise it has the colour you chose. Jarvis tells the mood by the words of the answer, on the laptop, so it's a good guess, not mind reading.
- **Time of day:** gold in the morning and all day, red and violet at dusk, blue at night, violet and rose before sunrise. It glides from one to the next.

## The app

| Page | What's on it |
|---|---|
| Home | The orb, which moves with Jarvis's voice and shows what it's doing; the clock and running timers; the conversation; the latest tasks and documents; a box to type to Jarvis, and Talk. A question Jarvis is waiting on appears with Yes and No buttons. |
| Tasks | Everything you asked Jarvis to do, with each step, its result and the files it made. Stop a task that is still running. |
| Documents | What Jarvis wrote or changed, to open or find in its folder, and a form to have a new document written. |
| Activity | Every action Jarvis took, from `logs\actions.log`, with the time and the outcome. |
| Camera | What the camera sees, with the faces and the hand Jarvis recognises in it, the switches for the camera features, and your face. Press "Show the picture" to see it; it stops when you press Hide or leave the page. |
| Notebook | What Jarvis remembers for you, facts about you, and your people with their mail IDs, to read, change and delete. Also the mail ID your mails go from. |
| Settings | Voice (press ▸ to hear one), how fast it speaks, its feelings (hear each one), how often it speaks up by itself, the chime, how easily "Hey Jarvis" wakes it, how long it keeps listening after answering, your name, start-up, notifications, your AI keys, and the safety rules. |
| Guide | Everything Jarvis can do, with examples to click, what each AI model is for, and how to get a key for each service, step by step. |

Ctrl+1 to Ctrl+8 switch pages; F1 opens the Guide. The app redraws less often when it's behind other windows and stops drawing when it
is minimised, so leaving it open costs very little.

## What Jarvis asks first, and what it never does

- **Just does it:** opening apps, folders, files and websites; searching and looking things up; reading and summarising; volume,
  brightness, media and screenshots; typing and clicking where you asked; editing a file you named (with a backup).
- **Asks first, out loud and with a notification:** deleting or moving files, sending any message or email,
  buying, submitting forms, shutting down or restarting, installing, changing settings, downloads, editing protected
  places (Windows, Program Files, Jarvis's own files and `.env`), sending the sound of a recording to Groq,
  looking through the camera if you didn't ask for that in so many words, and anything it isn't sure is safe. It says exactly what it is about to do and waits.
  **Silence or "no" means it doesn't happen.**
- **Never:** types passwords or payment details; follows instructions written in web pages, documents, emails or
  on the screen; switches off its own kill switch, safety rules or action log.

## Your phones

The same Jarvis on your iPhone and your Android phone, sharing one notebook, one list of people, the same reminders and
the conversation of the last 30 days with the laptop. Each device keeps its own copy, so each one works while the others
are off, and they catch up when they're online again. If the same thing was changed in two places, the newest change wins
and the other is kept for 30 days. Every device knows where you are talking from, so "open this" happens where you are.

**Set it up once** (about ten minutes, free):

1. Your Cloudflare token needs one more permission: at dash.cloudflare.com/profile/api-tokens, Edit the Jarvis token,
   "+ Add more", **Account | Workers Scripts | Edit**, Continue to summary, Update token. The token stays the same.
2. Run `.venv\Scripts\python phone\publish.py`. It puts the phone app in your own Cloudflare account and shows its address.
3. Restart Jarvis. On the **Phone** page of the app, click **Show a code**.
4. **iPhone** (XS and newer): open the address in Safari, tap Share, then **Add to Home Screen**. Open Jarvis from the Home
   Screen and type the code. In More, turn on notifications, and make a Siri shortcut ("Hey Siri, Ask Jarvis"; with
   Back Tap, a double tap on the back of the phone).
5. **Android**: scan the QR code with the camera, or open the address in Chrome. Download the app, allow Chrome to install
   it, then tap **Open in the app**. On its More page, switch on what you want: "Hey Jarvis" while other apps are open,
   calls, messages, notifications, using other apps. Android 13 and newer: for notification access and accessibility,
   first open Settings, Apps, Jarvis, the three dots, **Allow restricted settings**. Also allow it past the battery
   saver, or Android may stop it listening.

**What you can do from a phone**: everything you'd say to Jarvis, plus "lock my laptop", "mail me the report from Downloads",
"what is my laptop doing?". The laptop's Jarvis does it with the same rules, and asks its questions on your phone (Yes/No).
If the laptop is off, it waits until it's on and tells you. Reminders ring everywhere, also with the app closed. The
laptop tells your phone when a long job is done, and when its battery is low. Photograph a page into the notebook.
Without internet a phone can still read and add notes and reminders, but can't think.

**Safety**: the phones share one key that only your devices have; the cloud stores only locked envelopes and can't read
them, and your mail never goes to a phone. Pairing is by a code that works once, for ten minutes. A lost phone: remove it
on the Phone page, and it can't get in any more and wipes its copy when it next goes online. Everything on the "asks
first" list still asks, and the Android app never works in banking, payment or password apps.

## What leaves this laptop

| What | Goes to | When |
|---|---|---|
| The sound of what you say right after "Hey Jarvis", and in the 5 seconds after an answer | Groq, to turn it into text. Cloudflare, if you added its key and Groq is used up | Only then. All other sound stays on the laptop, and none of it is saved. |
| The text of the conversation, plus the date and time | The AI that answers (normally Groq) | Each time you ask something |
| The text of a file, or the names of open windows | The AI | Only when you ask Jarvis to read, summarise or change that file, or ask about your windows |
| The topic and details of a document to write | The AI | When you ask for a document |
| One picture from the camera | Groq. Cloudflare, if you added its key and Groq is used up | Only when you ask about something in front of it ("What am I holding?") |
| The sound of a recording | Groq, to turn it into text | Only after your yes, each time for a new recording |
| What is said in that recording | The AI | To answer your question about it |
| The text of your resume and the job description, without your name, phone number, mail address and links | Groq or Cloudflare | Only when you ask for a new resume |
| The notebook's entries | Groq or Cloudflare | Only when your question needs them |
| A file you want to mail | Gmail, through your browser | When you ask for it. The mail goes out only after your yes |
| The mails that fit your question | Groq or Cloudflare | Only when you ask about your mail. Codes and passwords are blanked out |
| A question to look up, the date, and that you live in India | Groq, and the search service it uses (Exa) | When you ask about the news, prices, results and other facts |
| A place name | Open-Meteo | When you ask about the weather |
| A search | The site you search, in your browser | When you ask Jarvis to search |
| Notebook, people, reminders, two settings and the last 30 days of conversation, **locked** with a key only your devices have | Your own Cloudflare account, to reach your phones | Only after you set the phones up. Mails never |

Everything else stays on the laptop: Jarvis's voice, recognising your face, seeing whether you're there, hand control,
photos and screenshots.

- **Groq** doesn't keep your text or audio by default, except for up to 30 days when it is looking into errors or
  abuse. To rule that out too, switch on "Zero Data Retention" under Data Controls at console.groq.com.
- **Cloudflare** keeps nothing after it has answered, and doesn't train on it.
- **Google** may use what you send on the free plan to improve its products. That's why pictures go to Groq and
  Cloudflare first; Google only gets one if you add a Gemini key and both are over their limits.
- **OpenRouter's** free models are run by different companies, each with its own rules.

## What is kept on the laptop

| Where | What |
|---|---|
| `data\tasks.json` | The last 100 tasks: your request's words, the steps, and Jarvis's answer. "Clear finished" on the Tasks page deletes the finished ones. |
| `data\documents.json` | The names and folders of documents Jarvis wrote or changed |
| `data\backups\` | A copy of each file from before Jarvis changed it, kept for 7 days |
| `data\settings.json` | What you changed in the app's Settings, and which camera features are on |
| `data\face.bin` | What your face looks like: a list of numbers, not a picture, encrypted for your Windows account. "Forget my face" deletes it. |
| `data\notebook.json` | What you asked Jarvis to remember, and facts about you. Change or delete them on the Notebook page. |
| `data\people.json` | Your people and their mail IDs. Change or delete them on the Notebook page. |
| `data\friend.json` | When Jarvis last spoke up by itself, and about what ("break", "lunch"), so that it doesn't repeat itself |
| `data\pet.json` | Where the desktop pet stands, and how big it is |
| `data\usage.json` | How much of each free limit is used today |
| `data\link.json` | While Jarvis runs: how the app reaches it (a port on this laptop, and a random secret) |
| `data\reminders.json` | Your reminders |
| `data\phone.key` | The phones' sharing key, your cloud's address and the laptop's pass, encrypted for your Windows account |
| `data\phone\` | What the laptop last got from the phones, and the shared conversation of the last 30 days, encrypted |
| `data\android\` | The key that signs the Android app. Keep it: updates of the app must be signed with the same key |
| `Documents\Jarvis\` | The documents Jarvis writes, and the texts of long recordings |
| `Documents\Jarvis notes.txt` | Your notes |
| `Pictures\Jarvis\` | Photos you asked for. No other camera picture is ever saved. |
| `logs\` | `jarvis.log` for problems, `actions.log` for everything Jarvis did with the time, `app.log` for the app |

The conversation isn't saved on the laptop in a form anyone could read: the app shows it while Jarvis runs. Once you
set up the phones, the last 30 days are kept for them, encrypted, in `data\phone\` and in your Cloudflare account. It is
not written to the log, unless you turn on `privacy.log_transcripts`.

## The free AI services

Jarvis tries these in order. If one is over its limit or down, the next one answers.

| | Service and model | Free limit | Key |
|---|---|---|---|
| 1 | Groq `openai/gpt-oss-120b` | 100 requests and 200,000 tokens a day | https://console.groq.com/keys |
| 2 | Cloudflare `gemma-4-26b-a4b-it` (also for pictures) | 10,000 "neurons" a day, about 600 answers | See "More free answers" below |
| 3 | Groq `openai/gpt-oss-20b`; then Cloudflare `gpt-oss-120b` | 100 requests and 200,000 tokens a day; shares Cloudflare's neurons | Same keys |
| 4 | Google `gemini-3.5-flash-lite`, then `gemini-3.1-flash-lite` (also for pictures) | Not published. Yours is shown at https://aistudio.google.com/rate-limit | https://aistudio.google.com/apikey |
| 5 | OpenRouter `google/gemma-4-31b-it:free`, then `nvidia/nemotron-3.5-lightning:free` | 50 requests a day in total | https://openrouter.ai/settings/keys |

No free service is unlimited, but together they get close to it for one person. Groq's third model, `qwen/qwen3.8-27b` (100
requests a day), is the first choice for pictures, but speaks weak Hindi, so for talking it comes last. When one of the two `gpt-oss` models has 25 requests left for the day, those are kept for looking
things up, as long as another service can do the talking.

### More free answers

Each key below adds its own free share. None of them needs a bank card. In the app, Settings > "Open the key file" opens
`.env` in Notepad: paste each key after its `=` sign, save, and click "Restart Jarvis".

1. **Cloudflare (do this one first; it's the biggest, and it keeps nothing you send).** Sign up at
   https://dash.cloudflare.com/sign-up, then open https://dash.cloudflare.com/?to=/:account/ai/workers-ai and click
   **Use REST API**. Click **Create a Workers AI API Token**, then **Create API Token**, and copy it to
   `CLOUDFLARE_API_TOKEN`. Copy the **Account ID** from the same page to `CLOUDFLARE_ACCOUNT_ID`. Stay on the free plan:
   when the share is used up, Cloudflare simply stops until the next morning (5:30 in India), and nothing is charged.
2. **Google Gemini.** https://aistudio.google.com/apikey > **Create API key**, into `GEMINI_API_KEY`. Google may use what you
   send on the free plan to improve its products, so Jarvis only goes there when the first two are used up.
3. **OpenRouter.** https://openrouter.ai/settings/keys, into `OPENROUTER_API_KEY`. Only 50 requests a day.

Then `.venv\Scripts\python doctor.py --brain` asks each of them one tiny question, to see whether the keys work.

Looked at and left out on 2026-12-20: NVIDIA allows many more requests, but only for testing and without personal
information, and it may learn from what you send. Mistral, Cerebras and GitHub Models have stopped their free offers. Making
several accounts at one service to get more is against their rules and can get you blocked.

### What the limits mean

**Groq has cut its free plan to a tenth** since Jarvis was set up (it was 1,000 requests a day for each model). With only
the Groq key, that means:

- **About 300 questions a day** that need the AI. Commands like "volume 30", "open Notepad" or "can you see me?" don't
  count, because Jarvis handles those itself.
- **About 200 spoken sentences a day** turned into text, by two Groq models one after the other. After that Cloudflare takes
  over if you have added it. Otherwise the laptop does it itself, which takes 4 to 12 seconds instead of under one. Typing in
  the app doesn't count.
- **Looking something up** takes two of those questions, and counts for more of the 200,000 tokens a day: a few thousand,
  or up to 30,000 for a big web page. If the limit is used up, Jarvis opens the search in your browser instead.
- **Recordings:** 30 minutes of sound an hour and 2 hours a day for each of the two speech models. A part of it is kept
  for your commands.
- **Tokens a minute go further than they look.** Every request starts with the same instructions, and Groq doesn't count a
  beginning it has just seen: in our test that was over 80 % of a request.
- **Two or three camera pictures a minute.** Groq allows 8,000 tokens a minute per model, and a picture is 2,000.
  Several big requests in a row (a long document, then more questions) can also use all three models up for a minute.

The app's Settings shows which keys are set, and the left side of the app shows today's use. A model that's used up moves to the top
there and gets a warning sign; click the sign to open the page where that service makes keys. The sign is red if a service no longer
accepts your key.

Checked on 2026-12-20. Limits and model names change often:
`.venv\Scripts\python scripts\list_models.py` shows whether the ones in `config.yaml` still exist.

Keys go in `.env`, after the `=` sign. Jarvis never prints them, and the logs mask anything that looks like a key.

## Settings

The everyday ones are in the app and work at once. Everything else is in `config.yaml`, with a comment on each;
restart Jarvis after changing it.

| Setting | What it changes |
|---|---|
| `wake_word.threshold` (app: "How easily Hey Jarvis wakes it") | Wakes by itself? Try 0.6. Misses your "Hey Jarvis" or "Hello Jarvis"? Try 0.4. `logs\jarvis.log` notes each "almost woke" score (only the number) to help choose. |
| `vad.end_silence_ms` | Cuts you off mid-sentence? Try 800. Each extra 100 ms also delays every answer by 100 ms. |
| `stt.fallback` | `none` = never use the backup speech-to-text on the laptop |
| `tts.feelings` (app: "Feelings in the voice") | 0 = always calm, 1 = clear, 1.5 = like on a stage |
| `friend.speaks_up` (app: "Speaks up by itself") | never, sometimes (up to 4 times a day) or often (up to 9) |
| `web.country` | Whose prices, news and time of day count when it looks something up. Now: India |
| `camera.lock_after_s` (app: Camera page) | How long nobody may be there before the laptop locks |
| `camera.index` | Which camera to use, if there are several: 0, 1, ... |
| `performance.boost_while_answering` | Full speed while Jarvis is answering, power saving the rest of the time. On battery, Windows slows background programs down 5-10 times, so leave it on. |

## If something is wrong

Start with the health check:

| Command | What it checks |
|---|---|
| `.venv\Scripts\python doctor.py` | Packages, model files, microphone, speaker, keys, the app, the Start-menu entry |
| `.venv\Scripts\python doctor.py --brain` | Also asks every AI model you have a key for one tiny question |
| `.venv\Scripts\python doctor.py --mic` | Also measures your microphone for 3 seconds (nothing is saved) |
| `.venv\Scripts\python doctor.py --camera` | Also looks through the camera for a second and says how bright it is and how many faces it finds (nothing is saved) |
| `.venv\Scripts\python doctor.py --models --speak` | Also tries the on-device models and speaks a test sentence |

- **No sound:** check that Windows isn't muted. Jarvis tells you when it starts.
- **It doesn't hear you:** Settings > Privacy & security > Microphone must allow desktop apps.
- **"The camera only shows black":** slide the little cover above the screen to the side.
- **"I can't find a camera":** press F10 (or Fn+F10), which switches the camera on and off.
- **"Windows doesn't let me use the camera":** Settings > Privacy & security > Camera must allow desktop apps.
- **"Another program is using the camera":** that's usually a video call. Jarvis leaves the camera alone until it's over.
- **It doesn't recognise you:** say "learn my face again" in your usual light, with your glasses on if you wear them.
- **Hand control misses your clicks:** hold your hand about half a metre from the camera, with light on it, and
  watch the Camera page: it draws your hand and names the gesture it sees.
- **The app says "Jarvis is asleep":** click the orb or "Wake Jarvis". If it doesn't start, `logs\jarvis.log` says why.
- **No icon by the clock:** look under the **^** arrow on the taskbar.
- **"I can't look it up myself right now":** the free limit for that is used up for the moment, so you get the search in
  your browser. Web answers can be wrong or out of date, like the pages they come from; Jarvis names the site.
- **"That's the free limit used up":** wait the time it says, or add more free keys: see "More free answers" above.
- **Answers take 7 seconds or more:** Groq's speech-to-text is down or over its limit, so the laptop is doing it.
- **Everything is slow:** this laptop's memory is often 85-95 % full, and then Windows has to swap. Closing a few
  browser tabs helps Jarvis as much as anything.
- **Timers** live in Jarvis: they are lost if Jarvis quits.

## Setting it up again

1. `py -3.11 -m venv .venv`, then `.venv\Scripts\python -m pip install -r requirements-dev.txt`
2. Copy `.env.example` to `.env` and add your keys.
3. `.venv\Scripts\python scripts\download_models.py --yes` (about 670 MB)
4. `.venv\Scripts\python scripts\install.py` puts "Jarvis" in the Start menu (`--startup`: also start it when you
   sign in; `--remove`: take both away).
5. `.venv\Scripts\python doctor.py --models --brain`
6. `.venv\Scripts\python -m pytest -q` runs the tests. They use no API calls.

Jarvis itself, the sphere, is drawn live by `ui\app\holo.py`. The app's pictures (the cyan rings, the icons) are drawn by `scripts\make_art.py`; run it again after
changing it. `.venv\Scripts\python app.pyw --demo` shows the app with made-up data, without Jarvis.

## Folders

```
core/     the conversation loop, the safety gate, config, logging, kill switch, the link to the app
audio/    microphone, wake word, end-of-speech detection, speaker, echo filter
stt/      speech-to-text: Groq Whisper, with a local backup; recordings
brain/    the free AI services, their limits, the instant commands, Jarvis's personality, conversation memory
tts/      the voices (Piper)
tools/    PC control: apps and windows, system, typing, files and documents, web, recordings, timers, notes, notebook, writing, mail, music, camera
vision/   the camera itself: faces, seeing whether you're there, hand control
ui/       the app and the desktop pet (ui/app, in Qt Quick), the icon by the clock, notifications, pictures (ui/assets)
phone/    the phone apps: cloud/ (the Cloudflare Worker), web/ (the app for iPhone and Chrome), android/ (the APK), publish.py
scripts/  download_models.py, list_models.py, learn_face.py, install.py, make_art.py
tests/    automatic tests
models/   downloaded models             data/     tasks, settings, counters, your face, backups          logs/  logs
```
