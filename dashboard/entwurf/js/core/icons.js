const icon = (shapes, attributes = "") =>
  `<svg viewBox="0 0 24 24" aria-hidden="true"${attributes}>${shapes}</svg>`;

const ICONS = {
  ceiling: icon('<path d="M5 3h14M12 3v7"/><circle cx="12" cy="14.500" r="4.500"/>'),
  table: icon('<path d="M9 5h6l2.500 7h-11ZM12 12v5M8 17h8M3 21h18"/>'),
  floor: icon('<path d="M9.500 2h5l2 6h-9ZM12 8v13M8 21h8"/>'),
  sensor: icon('<circle cx="12" cy="12" r="2.500"/><path d="M7 7a7 7 0 0 0 0 10M17 7a7 7 0 0 1 0 10"/>'),
  room: icon('<path d="M4 4h16v16H4ZM12 8.500v7M8.500 12h7"/>'),
  door: icon('<path d="M3 21h18M6 21V3h12v18M14.500 12v1"/>'),
  bin: icon('<path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13"/>'),
  play: icon('<path d="M8 5.500v13l11-6.500Z" fill="currentColor"/>'),
  pause: icon('<path d="M9 6v12M15 6v12"/>'),
  sun: icon(
    '<circle cx="12" cy="12" r="5"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.500 1.500M17.500 17.500 19 19M5 19l1.500-1.500M17.500 6.500 19 5"/>',
  ),
};
