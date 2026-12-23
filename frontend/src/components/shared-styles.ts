import { css } from "lit";

export const baseStyles = css`
  * {
    box-sizing: border-box;
  }
  button,
  input {
    font: inherit;
    color: inherit;
  }
  button {
    padding: 0;
    border: 0;
    background: none;
    cursor: pointer;
  }
  [hidden] {
    display: none !important;
  }
  :focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 3px;
  }
  .icon {
    width: var(--icon-size, 20px);
    height: var(--icon-size, 20px);
    fill: none;
    stroke: currentColor;
    stroke-width: var(--icon-stroke, 2);
    stroke-linecap: round;
    stroke-linejoin: round;
  }
  @media (prefers-reduced-motion: reduce) {
    * {
      animation: none !important;
      transition: none !important;
    }
  }
`;

export const buttonStyles = css`
  .round {
    display: grid;
    flex: none;
    place-items: center;
    width: 46px;
    height: 46px;
    border: 1px solid var(--border);
    border-radius: 50%;
    background: var(--glass);
    transition: background 0.15s;
  }
  .pill {
    display: inline-flex;
    align-items: center;
    gap: 9px;
    height: 46px;
    padding: 0 19px;
    border: 1px solid var(--border);
    border-radius: 999px;
    background: var(--glass);
    font-weight: 600;
    white-space: nowrap;
    transition:
      background 0.2s,
      color 0.2s,
      box-shadow 0.2s;
  }
  .round:hover,
  .pill:hover {
    background: #2a2e42e0;
  }
  @media (max-width: 620px) {
    .pill {
      padding: 0 15px;
    }
  }
`;

export const binStyles = css`
  .bin {
    --icon-size: 19px;
    display: grid;
    flex: none;
    place-items: center;
    width: 38px;
    height: 38px;
    border: 1px solid var(--border);
    border-radius: 50%;
    background: var(--glass-dense);
    color: var(--text);
  }
  .bin:hover {
    background: var(--glass-hover);
    color: #fff;
  }
`;
