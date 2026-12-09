"""JSON mode's schemas for three analysis stages, written out by hand.

JSON MODE. A language model writes its reply one token at a time, and
nothing checks the tokens against JSON grammar while it writes: a reply can
miss a comma, stop half way, or have a sentence around the object. With
JSON mode the provider is given a schema, and at every step it only lets the
model pick tokens that keep the text valid JSON of that shape (constrained
decoding). gemini.py sends these as `responseJsonSchema` with
`responseMimeType: application/json`; Groq ignores them.

It does not replace our checks. A stream can still be cut off (an error
mid-stream, an output limit), and a schema cannot say "this segment id is
one of the topic's own". So model.ModelCaller.ask still parses and validates
every reply against the pydantic shape, and code still checks the evidence.

WHY BY HAND. pydantic's own model_json_schema() (what the prompts show the
model) puts nested shapes under "$defs" and points to them with "$ref".
Gemini's schema support is a subset of JSON Schema; a flat schema with no
references is the form it is sure to accept. tests/test_json_schemas.py
checks that each one still has the same fields, required fields, types and
allowed values as its pydantic shape, so the two cannot drift apart.

The shapes: judge.TopicJudgement (stage 2), study_notes.StudyNotes and
StudyNotesCompletion (the per-topic notes and interview questions), and
notes.Notes (stage 3). A shape's lenient fields (`Any` in pydantic, checked
item by item in code) are described here as the prompt describes them, so
the model is steered to the exact form while code still tolerates slips.
"""

STRING = {"type": "string"}
INTEGERS = {"type": "array", "items": {"type": "integer"}}
STRINGS = {"type": "array", "items": STRING}

# judge.TopicJudgement
TOPIC_JUDGEMENT = {
    "type": "object",
    "properties": {
        "concepts": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "properties": {
                    "concept": STRING,
                    "status": {
                        "type": "string",
                        "enum": ["covered", "not_covered", "planned_for_later"],
                    },
                    "segment_ids": INTEGERS,
                    "what_it_is": STRING,
                },
                "required": ["concept", "status", "segment_ids", "what_it_is"],
            },
        },
        "qa_verdicts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "question_segment_ids": INTEGERS,
                    "verdict": {
                        "type": "string",
                        "enum": [
                            "correct",
                            "partly_correct",
                            "incorrect",
                            "deferred",
                            "not_answered",
                        ],
                    },
                    "explanation": STRING,
                    "complete_answer_should_include": STRING,
                },
                "required": [
                    "question_segment_ids",
                    "verdict",
                    "explanation",
                    "complete_answer_should_include",
                ],
            },
        },
        "improvement_tips": {"type": "array", "maxItems": 3, "items": STRING},
    },
    "required": ["concepts", "qa_verdicts", "improvement_tips"],
}

# questions.Question, one item of StudyNotes.questions. `level` and `scope`
# are plain strings in pydantic (checked in code); the prompt names them.
QUESTION = {
    "type": "object",
    "properties": {
        "concept_idx": {"type": "integer"},
        "level": STRING,
        "scope": STRING,
        "question": STRING,
        "key_points": STRINGS,
        "segment_ids": INTEGERS,
    },
    "required": [
        "concept_idx",
        "level",
        "scope",
        "question",
        "key_points",
        "segment_ids",
    ],
}

# study_notes.StudyNotes (a lecture from before schema v9)
STUDY_NOTES = {
    "type": "object",
    "properties": {
        "sections": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "properties": {
                    "heading": STRING,
                    "points": {"type": "array", "minItems": 1, "items": STRING},
                    "segment_ids": INTEGERS,
                },
                "required": ["heading", "points", "segment_ids"],
            },
        },
        "questions": {"type": "array", "items": QUESTION},
    },
    "required": ["sections"],
}

# study_notes.StudyNotesCompletion (schema v9 on): the same, plus a completed
# topic's "not taught but important for interviews" list.
STUDY_NOTES_COMPLETION = {
    "type": "object",
    "properties": {
        **STUDY_NOTES["properties"],
        "important_for_interviews": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"concept": STRING, "summary": STRING},
                "required": ["concept", "summary"],
            },
        },
    },
    "required": ["sections"],
}

# notes.Notes (stage 3)
NOTES = {
    "type": "object",
    "properties": {
        "strengths": {"type": "array", "minItems": 2, "maxItems": 3, "items": STRING},
        "top_improvements": {"type": "array", "maxItems": 3, "items": STRING},
    },
    "required": ["strengths", "top_improvements"],
}
