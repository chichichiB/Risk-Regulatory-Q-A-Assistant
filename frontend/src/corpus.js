// Display metadata for the frozen bilingual release (corpus/sources.json).
export const DOCUMENTS = {
  "osfi-e21": { code: "E-21", title: "Operational Risk Management and Resilience", authority: "OSFI" },
  "osfi-b10": { code: "B-10", title: "Third-Party Risk Management", authority: "OSFI" },
  "osfi-b13": { code: "B-13", title: "Technology and Cyber Risk Management", authority: "OSFI" },
  "osfi-b13-fr": { code: "B-13 FR", title: "Gestion du risque lié aux technologies et du cyberrisque", authority: "OSFI" },
  "osfi-cg": { code: "CG", title: "Corporate Governance", authority: "OSFI" },
  "basel-srp30": { code: "SRP30", title: "Basel Framework SRP30 Risk Management", authority: "BCBS" },
};

export const STATUS_LABELS = {
  answered: "Answered",
  insufficient_evidence: "Insufficient evidence",
  out_of_scope: "Out of scope",
  ambiguous_authority: "Ambiguous authority",
  ambiguous_version: "Ambiguous version",
  service_error: "Service error",
};

export const EXAMPLE_QUESTIONS = [
  "Selon la ligne directrice B-13 du BSIF, que faut-il faire après un cyberincident de gravité élevée ?",
  "Where within an institution should operational key risk indicators be used?",
  "Are customer relationships and employment contracts included in B-10's definition of third-party arrangement?",
  "What extra investigation is expected after a high-severity cyber incident?",
  "What are the basic components of a Risk Appetite Framework?",
];
