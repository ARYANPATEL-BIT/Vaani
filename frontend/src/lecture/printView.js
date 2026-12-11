/**
 * printView.js -- which sections each of the report's two PDFs holds, and
 * whether this lecture has each one. Pure: node tests it (printView.test.js);
 * PrintReport.jsx draws what it says.
 *
 *   notes   "Study notes", for students: the lecture's title and date, its
 *           topics, the study notes, and the interview questions with their
 *           answer outlines
 *   review  "Educator review": expectations, late start and length, minutes
 *           per topic (the structure), pauses, delivery, the class summary
 *           (the judge's concepts and verdicts), the feedback
 *           (improvements) and the evidence check
 *
 * A section the lecture does not have (its stage failed, or the report is
 * older than the section) is left out of the PDF: no title, no message.
 * Paper never carries an error; the report page names failed parts.
 */

export const PRINTS = {
  notes: {
    title: 'Study notes',
    button: 'Download study notes (PDF)',
    sections: ['topics', 'study', 'questions'],
  },
  review: {
    title: 'Educator review',
    button: 'Download educator review (PDF)',
    sections: ['expectations', 'timing', 'minutes', 'pauses', 'delivery', 'summary', 'feedback', 'evidence'],
  },
};

/** Section titles (the "Topics", "Timing" and "Evidence check" headings). */
export const SECTION_TITLE = {
  topics: 'Topics',
  study: 'Study notes',
  questions: 'Interview questions',
  expectations: 'Expectations',
  timing: 'Timing',
  minutes: 'Minutes per topic',
  pauses: 'Pauses',
  delivery: 'Delivery (measured)',
  summary: 'Class summary',
  feedback: 'Feedback for the educator',
  evidence: 'Evidence check',
};

/** ?print=notes is the study notes; anything else (the old ?print=1
 *  included) is the educator review, the closest to the old single PDF. */
export function printKind(param) {
  return param === 'notes' ? 'notes' : 'review';
}

const hasQuestions = (study) => study.topics.some((t) => t.questions.taught.length + t.questions.beyond.length > 0);

/** Does this lecture have `section`? `view`: buildReportView's view. */
export function available(view, section) {
  const study = view.study;
  switch (section) {
    case 'topics':
    case 'minutes':
      return Array.isArray(view.measured.topics) && view.measured.topics.length > 0;
    case 'study':
      return Boolean(study && study.topics.length > 0);
    case 'questions':
      return Boolean(study && hasQuestions(study));
    case 'expectations':
      return Boolean(view.expectations && !view.expectations.missing && view.expectations.text.trim());
    case 'timing':
    case 'pauses':
    case 'evidence':
      return true; // measured, or a count: every v3 report has them
    case 'delivery':
      return Boolean(view.measured.delivery?.lines); // undefined: an older report
    case 'summary':
      return Boolean(view.summary);
    case 'feedback':
      return Boolean(view.feedback);
    default:
      return false;
  }
}

/** [{ id, title, ok }] for one PDF, in print order. PrintReport.jsx draws
 *  only the ok ones. */
export function printSections(view, kind) {
  return PRINTS[kind].sections.map((id) => ({ id, title: SECTION_TITLE[id], ok: available(view, id) }));
}
