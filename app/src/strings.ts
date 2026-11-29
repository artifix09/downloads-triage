// Every word the app shows, in one place (D65). English only in version 1.

export const CATEGORIES = [
  "Important",
  "Documents",
  "Images",
  "Video and Audio",
  "Installers",
  "Archives",
  "Other",
  "Needs your look",
] as const;

export const IMPORTANT_SUBFOLDERS = [
  "Identity",
  "Finance",
  "Education",
  "Legal",
  "Medical",
  "Work",
] as const;

export const MAX_EDIT_ROUNDS = 3;

// D67: what each detector looks for, in plain words. The keys are the
// engine's detector ids (engine/detectors); tests/test_app_plain_words.py
// fails if the two lists differ.
export const DETECTOR_WORDS: Record<string, string> = {
  "identity.passport": "a passport",
  "identity.cnic": "an ID card (CNIC)",
  "finance.fbr": "a tax document",
  "finance.account": "bank account details",
  "education.fee_challan": "a fee challan",
  "education.degree": "a degree or transcript",
  "legal.tenancy": "a tenancy agreement",
  "work.employment": "an employment document",
  "medical.report": "a medical report",
};

// D67: every rule id the engine writes on a plan line, each with its own
// plain sentence in plain.ts. Checked against the engine by the same test.
export const PLAIN_RULE_IDS = [
  "rules.shape.link",
  "rules.shape.reserved-name",
  "rules.shape.unfilable",
  "rules.important.flagged",
  "rules.important.incomplete",
  "rules.junk.empty",
  "rules.junk.partial",
  "rules.junk.temp",
  "rules.duplicate.spare-copy",
  "rules.type-conflict",
  "rules.type",
  "rules.unknown",
  "model.classify",
  "model.omitted",
  "person.edit",
] as const;

export const t = {
  appName: "Downloads Triage",
  starting: "Starting…",
  engineFailed: "The app could not start its engine.",
  tidy: "Tidy my Downloads",
  tidyHint:
    "You will see a plan first. Nothing moves until you approve it, and everything can be undone.",
  nav: { home: "Home", history: "History", settings: "Settings" },
  mode: {
    local: "Local model (Qwen3.5 4B, on this PC)",
    small: "Smaller model (Qwen3.5 2B, on this PC)",
    rules: "Rules only (no model)",
  } as Record<string, string>,
  ruleOnly: "Sorting by rules only:",
  recoveryBanner:
    "A tidy-up stopped in the middle of moving files. Finish it, or put everything back, before starting a new one.",
  finish: "Finish it",
  putBack: "Put everything back",
  progress: {
    title: "Working…",
    scan: "Looking at your files",
    read: "Reading scans and documents",
    sort: "Sorting",
    check: "Checking the plan",
    apply: "Moving files",
    undo: "Putting files back",
    files: (n: number) => `${n} file${n === 1 ? "" : "s"}`,
    stop: "Stop",
    stopping: "Stopping…",
    stopHint: "Files already moved stay moved, and you can undo them.",
  },
  plan: {
    title: "Your plan",
    intro: (n: number) =>
      `${n} file${n === 1 ? "" : "s"}. Check the plan, change any line you disagree with, then approve.`,
    approve: "Approve and tidy",
    cancel: "Leave everything as it is",
    keep: "Keep here",
    moveTo: (c: string) => `Move to ${c}`,
    quarantine: "Quarantine",
    subfolder: "Sub-folder",
    agentSays: "The agent says:",
    ruleSays: "Rule:",
    important: "Looks important",
    confidence: (c: number) => `${Math.round(c * 100)}% sure`,
    change: "Change",
    sendEdits: (n: number, round: number) =>
      `Use my ${n} change${n === 1 ? "" : "s"} (round ${round} of ${MAX_EDIT_ROUNDS})`,
    noMoreRounds: `You have used all ${MAX_EDIT_ROUNDS} rounds of changes. Approve or leave everything as it is.`,
    editRefused: "That change was not made:",
    pendingFirst: "Use or drop your changes before approving.",
    dropEdits: "Drop my changes",
    nameMark: "File name",
    destination: "Goes to",
    stays: "Stays where it is",
  },
  plain: {
    looksLike: (what: string, where: string) => `Looks like ${what}, so it goes to ${where}.`,
    incomplete: (what: string) => `Looks like ${what}, but the download may not have finished.`,
    and: " and ",
    somethingImportant: "something important",
    forYou: "Left for you to look at.",
    toQuarantine: "It goes to Quarantine, where you can get it back.",
    empty: "The file is empty.",
    partial: "A download that never finished.",
    temp: "A temporary file.",
    spareCopy: "An exact copy of another file, which stays.",
    typeConflict: "Its name says one kind of file, but its contents say another.",
    byType: (category: string) => `Sorted into ${category} by its kind of file.`,
    byTypeNoCategory: "Sorted by its kind of file.",
    unknownType: "The app does not know this kind of file, so it goes to Other.",
    link: "This is a link to somewhere else, so the app will not file it.",
    reservedName: "Windows does not allow this name inside a folder.",
    unfilable: "The app cannot file this one safely.",
    agentSorted: (category: string) => `The agent sorted this into ${category}.`,
    agentUnsure: "The agent was not sure about this one.",
    agentOmitted: "The agent did not decide on this one.",
    personEdit: "You chose this.",
    savedRule: (category: string) => `One of your saved rules sends this to ${category}.`,
    goesTo: (category: string) => `Goes to ${category}.`,
    goesElsewhere: "Goes to the folder shown.",
    stays: "Stays where it is.",
    details: "Details",
    outcome: {
      kept: "It was left where it was.",
      moved: "It was moved.",
      undone: "It was moved, then put back.",
      "not moved": "It was not moved.",
    } as Record<string, string>,
  },
  g7: {
    title: "This is a big change",
    body: (n: number, total: number, mb: string) =>
      `This plan quarantines ${n} of ${total} files (${mb}). Quarantine is a move into Downloads\\_Quarantine, and it can be undone.`,
    yes: "Yes, go ahead",
    no: "No, don't move anything",
  },
  done: {
    applied: "Done.",
    moved: (n: number) => `${n} file${n === 1 ? "" : "s"} moved`,
    quarantined: (n: number) => `${n} file${n === 1 ? "" : "s"} put in quarantine`,
    kept: (n: number) => `${n} kept where ${n === 1 ? "it was" : "they were"}`,
    undo: "Undo everything",
    undoing: "Putting files back…",
    undone: "Everything is back where it was.",
    undoPartial: "Undo finished.",
    putBack: (n: number) => `${n} file${n === 1 ? "" : "s"} put back`,
    leftAlone: (n: number) =>
      `${n} file${n === 1 ? " was" : "s were"} moved again since, so ${n === 1 ? "it was" : "they were"} left where ${n === 1 ? "it is" : "they are"}.`,
    foldersLeft: (n: number) =>
      `${n} empty folder${n === 1 ? "" : "s"} the tidy-up made ${n === 1 ? "is" : "are"} left in place; the app never deletes anything.`,
    recovered: "The interrupted tidy-up is settled.",
    cancelled: "Nothing was moved.",
    stopped: "Stopped.",
    stoppedMoved: "Files moved before you pressed Stop stay moved. You can undo them.",
    halted: "Something went wrong while moving files, so the app stopped.",
    keepAsIs: "Keep things as they are",
    home: "Back to Home",
    failed: "The run ended with an error:",
  },
  history: {
    title: "History",
    empty: "No tidy-ups yet.",
    open: "Show files",
    why: "Why?",
    undoRun: "Undo this tidy-up",
    choose: "Choose this file to put back",
    undoChosen: (n: number) => `Undo ${n} chosen file${n === 1 ? "" : "s"}`,
    outcome: {
      kept: "Kept",
      moved: "Moved",
      undone: "Put back",
      "not moved": "Not moved",
    } as Record<string, string>,
    status: {
      applied: "Tidied",
      undone: "Undone",
      cancelled: "Cancelled",
      stopped: "Stopped",
      halted: "Stopped by a problem",
      started: "In progress",
    } as Record<string, string>,
    back: "Back",
    close: "Close",
    acceptance: (kept: number, total: number) =>
      `You kept ${kept} of ${total} suggestions as they were (${Math.round((100 * kept) / total)}%).`,
  },
  setup: {
    title: "The local model",
    checking: "Checking the local model…",
    ready: "The model is ready.",
    noOllama:
      "Ollama is not installed. The local model runs in Ollama, a free program. To install it, copy this address into your browser:",
    notRunning: "Ollama is installed, but it did not start. Restart the PC, then open Settings again.",
    rulesUntil: "Sorting uses rules only until then.",
    missing: "The model is not downloaded yet. Sorting uses rules only until it is.",
    different:
      "The model on this PC is not the version this app was tested with, so sorting uses rules only.",
    unknown: "The model could not be checked.",
    download: "Download the model (about 3.3 GB)",
    downloading: (percent: number | null) =>
      percent === null ? "Downloading…" : `Downloading… ${percent}%`,
    downloadHint: "You can keep using the app; sorting uses rules only until the download ends.",
    lowMemory: (gb: number) =>
      `This PC has ${gb} GB of memory. The local model needs about 8 GB, so rules only may work better here.`,
  },
  settings: {
    title: "Settings",
    mode: "How files are sorted",
    smallNote: "Not offered yet: this model has not passed the app's checks (D59).",
    saved: "Saved.",
    keepList: "Always keep",
    rules: "Saved rules",
    none: "None.",
    readOnly: "These are shown here and cannot be changed in this version.",
  },
  untitled: "(no name)",
  busy: "Please wait…",
};
