"""Spoken and typed commands in an interview: matched in CODE, not by the
model, against [interview.phrases] in config.toml.

A command must be the WHOLE utterance: after single filler words ("please",
"okay", "ji") are trimmed from both ends, what is left must equal one of
the command's phrases, and the utterance may be at most
[interview].command_max_words long. So "skip" and "can you repeat that"
are commands, while "I'd skip the cache layer" stays an answer: it merely
contains a command word.

Words are compared after lower-casing and trimming punctuation from each
word's ends. Not with a \\w regular expression: in Devanagari the vowel
signs (matras) are not "word" characters, so "दोबारा" would be torn apart.

A trailing "done" phrase ("done", "that's it", "bas", "हो गया") marks the
end of an answer: `strip_done` removes it, so it is never scored as part of
the answer.
"""

from vaani.config import InterviewSettings

COMMANDS = ("repeat", "skip", "hint", "dont_know", "end")
# Trimmed from each word's ends: ASCII punctuation, curly quotes, the
# ellipsis and the Devanagari danda.
_PUNCTUATION = "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~‘’“”…।"


def words(text: str) -> list[str]:
    """Lower-cased words, punctuation trimmed from their ends; empty ones
    dropped. "Skip, please!" -> ["skip", "please"]."""
    out = [w.strip(_PUNCTUATION) for w in text.lower().split()]
    return [w for w in out if w]


def match(text: str, cfg: InterviewSettings) -> str | None:
    """The command `text` is, or None when it is an answer."""
    said = words(text)
    if not said or len(said) > cfg.command_max_words:
        return None
    fillers = set(cfg.phrases.fillers)
    while said and said[0] in fillers:
        said.pop(0)
    while said and said[-1] in fillers:
        said.pop()
    core = " ".join(said)
    for command in COMMANDS:
        if core in {" ".join(words(p)) for p in getattr(cfg.phrases, command)}:
            return command
    return None


def strip_done(text: str, cfg: InterviewSettings) -> str:
    """`text` without a trailing done phrase (repeated: "done, that's it")."""
    tokens = text.split()
    done = sorted(
        (words(p) for p in cfg.phrases.done), key=len, reverse=True
    )  # longest first: "i'm done" before "done"
    cut = True
    while tokens and cut:
        cut = False
        plain = words(" ".join(tokens))
        if len(plain) != len(tokens):
            break  # a token that is only punctuation: leave the text alone
        for phrase in done:
            if phrase and plain[-len(phrase) :] == phrase:
                tokens = tokens[: -len(phrase)]
                cut = True
                break
    return " ".join(tokens).strip()


def phrase_for(command: str, cfg: InterviewSettings) -> str:
    """What an interview.command control message stands for: the command's
    first phrase, sent through the same path as typed text."""
    return getattr(cfg.phrases, command)[0]
