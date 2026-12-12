# Guitar Practice

A desktop trainer for learning the full fretboard of an Ibanez GRG170DX-BKN. Practice uses active recall on a physical guitar and records manual performance ratings. Note-name answers can also be checked by the app.

## Run locally

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run these commands from the project directory.

```sh
uv sync --locked
uv run --no-sync guitar-practice
```

Dependency installation needs access to a package index. Once installed, the app works offline. On KDE/Wayland, Qt uses the desktop platform automatically. If you need to choose explicitly, set `QT_QPA_PLATFORM=wayland` or `QT_QPA_PLATFORM=xcb` before launch. The project uses Qt Widgets, SQLite and Python's standard library for portable behavior on Linux and Windows.

```sh
QT_QPA_PLATFORM=offscreen uv run --no-sync pytest
QT_QPA_PLATFORM=offscreen uv run --no-sync guitar-practice --smoke-test
```

On Windows PowerShell, set `$env:QT_QPA_PLATFORM = 'offscreen'` before the test commands. Run the application without that environment variable for normal use. Set `GUITAR_PRACTICE_DB` to an absolute file path to use a separate SQLite profile. By default, data lives in Qt's per-user application data location.

Under **Settings → Display**, **Master UI scale** adjusts controls, spacing, diagrams, and text. **UI font scale** adjusts text relative to the master scale. For example, 150% master and 100% font gives 150% text. **Apply scales** saves both values and updates the open window. KDE's per-monitor display scale still applies.

## Practice

Pick any stage in **Note practice** or customize its strings, fret range and question types. Use Space to reveal, Enter to submit or continue, and Escape to pause. After revealing a note, press 1 for Again, 2 for Hard, 3 for Good, or 4 for Easy. The number row and keypad both work. F11 toggles full screen. In **Chord transitions**, follow the beat counter and rate each directed transition independently when the set ends. **Statistics** offers separate heatmaps for identification, location recall and physical execution.

In **Chord practice**, choose **Guided** to see finger positions, tablature, and technique tips for every chord as it opens. Pick from 40 selections based on difficulty, genre, technique, or key. Each selection uses voicings available in the active tuning. Use **Previous chord** or **Next chord** to work through it at your own pace. Space and Enter advance. Guided practice contributes practice time. Choose **Recall** for scored flashcards and spaced reviews. Backspace goes to the previous chord in either mode and keeps any ratings already recorded.

**About this chord** appears below the playing instructions in **Chord practice** and **Chord library**. The notes describe styles, characteristic intervals, and related progressions. [Fender on power chords](https://www.fender.com/articles/chords/what-is-a-power-chord) · [Guitar World on funk chords](https://www.guitarworld.com/lessons/artist-lessons/70s-funk-guitar-masterclass) · [Berklee on harmony](https://assets.online.berklee.edu/handbooks/berklee-online-piano-handbook.pdf)

In **Scale practice**, check the scales you want to mix, choose a starting string and fret range, and select one or two octaves. Each fret in the range gives a different starting position in the active tuning. Play up and back from the marked root, press Space to reveal the diagram, then rate your attempt with 1–4. Ratings count toward your practice history and adaptive reviews.

In **Scale explorer**, choose a scale and a starting string and fret, or click the fretboard to change the starting position. The diagram updates immediately. Orange marks the root in each octave and cyan labels the other scale degrees. Follow the string and fret sequence below the diagram to ascend, then reverse it to descend.

In **Chord transitions**, **Start progression** opens a preview. Press **Start** when your guitar is ready. In **Note practice**, the full-neck toggle keeps the full neck visible across cards. A custom fret range follows you between cards and temporarily shifts when the current note falls outside it.

In **Metronome**, choose a genre and pattern under **Beat**, set the tempo, and press **Start**. Each pattern shows its time signature, including patterns that alternate meters. BPM measures quarter notes in every meter. Tempo changes restart the drum groove from its first beat once the new loop is ready. Choose **Click only** to use the metronome tones.

**A4 reference** controls the frequency of concert A. Changing to E♭ standard lowers each open string by a semitone and leaves the A4 reference at its selected frequency.

## Practice users

The app starts with a **Standard** user. Practice history from older versions belongs to Standard. Add users in **Settings → Users and statistics**, and switch users with the dropdown beside **Full screen**. With multiple users, confirm the last-used user or choose a different one when the app opens. Switching users ends the current round and saves its progress under the user who started it.

Practice time, card reviews, and statistics are kept per user. Display and instrument settings are shared. To reset statistics, choose the user in **Settings → Users and statistics**, then choose **Reset today** or **Reset all history** and confirm. Resetting today uses the local calendar day and retains reviews earned from earlier practice.

The **Fretboard explorer** supports click-to-inspect notes, pitch-class matches, octaves, intervals and scales. The **Chord library** includes shape comparison, diagrams, technique and TAB. Settings apply to all sections. An optional local photograph can be calibrated with four landmarks in a straight-on image: the low and high strings at the nut and at the 24th fret. The app maps the same vector overlays onto the calibrated fretboard. For a strongly angled, curved or distorted photo, use the vector view.

## Design

- `music` owns pitch, tuning and fretboard positions. Positions use conventional string numbers 6 through 1 from bass to treble. MIDI and equal temperament drive pitch and frequency.
- `exercises` builds deterministic candidate pools from the tuning and constraints. The UI records answer checking and self-rated playing as distinct skills. An audio detector could supply an observation at the answer-checking boundary in a future release.
- `chords` combines curated open shapes with movable templates. It validates every displayed shape against the active tuning, including root, inversion, interval completeness and finger/barre consistency. A custom tuning can have fewer available chords if no supported template fits.
- `learning` uses rating-based interval scheduling. Again schedules 10 minutes, Hard uses at least one day and a 1.2× interval, Good starts at one day then grows by 2.2×, and Easy starts at three days then grows by 3.2×. Review intervals are capped at 180 days. The adaptive queue interleaves due, unseen and consolidation cards in a repeating sequence (due, new, consolidation, due, new) while drawing from available categories if a lane is empty. Candidates appear once before the queue repeats. Note cards are eligible for review when either recall or execution is due.
- `store` records attempts, per-skill review state and shared practice-duration groups in SQLite. Practice date summaries use local days. Tuning is part of review and position identity.
- `geometry` owns reversible fretboard coordinates and photo calibration. `fretboard` uses QPainter vectors for the instrument and overlays. Qt pages in `practice`, `reference` and `progress` share that renderer.
- The vector instrument follows the published 648 mm scale, 24 frets, 43–58 mm neck taper and sharktooth layout. The body and headstock are stylized. Exact fret spacing follows the 12-tone equal-tempered scale. [Ibanez GRG170DX specifications](https://www.ibanez.com/asia/products/detail/grg170dx_2y_05.html)

PySide6 and Shiboken are available under LGPLv3/GPLv3 or a Qt commercial license. [Qt for Python licensing](https://doc.qt.io/qtforpython-6/licenses.html)

The metronome uses edited **Virtuosity Drums** recordings by Versilian Studios and Karoryfer Samples, performed by Austin McMahon and released under CC0 1.0. [Source recordings and license](https://github.com/sfzinstruments/virtuosity_drums/tree/9f04cf9a734527edfbb0a4eee1f674e45bbf71bc)
