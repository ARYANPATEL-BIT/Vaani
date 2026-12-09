"""JSON mode's schema for the interview's scoring request, written by hand.

What JSON mode is, and why the schema is written out without "$ref": see
vaani/lectures/json_schemas.py, which does the same for Observe's stages.

The shape is scoring.ScoringReply as the PROMPT shows it
(prompts.list_schema("answers", AnswerResult)): {"answers": [AnswerResult]}.
In pydantic `answers` is untyped (scoring.py checks every entry on its own);
here each entry is described exactly, so the model is steered to the right
form while code still tolerates a slip.

One difference from pydantic, on purpose: a key point's `result` is a plain
string there (checked in code against scoring.VALUE) and an enum here, so the
model can only write covered, partly or missed. tests/test_scoring_schema.py
checks this schema against the pydantic shapes with that enum set aside, and
checks the enum is exactly scoring.VALUE's keys.
"""

STRING = {"type": "string"}
STRINGS = {"type": "array", "items": STRING}

POINT_RESULT = {
    "type": "object",
    "properties": {
        "point": {"type": "integer"},
        "result": {"type": "string", "enum": ["covered", "partly", "missed"]},
        "quotes": STRINGS,
    },
    "required": ["point", "result", "quotes"],
}

WRONG_STATEMENT = {
    "type": "object",
    "properties": {
        "quote": STRING,
        "why": STRING,
        "correct": STRING,
        "cites": STRINGS,
    },
    "required": ["quote", "why", "correct", "cites"],
}

ANSWER_RESULT = {
    "type": "object",
    "properties": {
        "question": {"type": "integer"},
        "points": {"type": "array", "items": POINT_RESULT},
        "wrong": {"type": "array", "items": WRONG_STATEMENT},
        "improve": STRINGS,
    },
    "required": ["question", "points", "wrong", "improve"],
}

SCORING = {
    "type": "object",
    "properties": {"answers": {"type": "array", "items": ANSWER_RESULT}},
    "required": ["answers"],
}
