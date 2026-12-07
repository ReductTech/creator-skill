import type {} from '../../types/math-field';
import { useEffect, useRef, useState, type HTMLAttributes, type ReactNode } from 'react';
import { classNames } from '../utils';

let mathliveRequest: Promise<unknown> | null = null;
let staticMathRequest: Promise<typeof import('../../vendor/mathlive/mathlive-ssr.min.mjs')> | null = null;

type MathFieldElement = HTMLElement & {
  value: string;
  readOnly: boolean;
  virtualKeyboardMode: string;
};

function ensureMathlive() {
  if (typeof window === 'undefined') return Promise.resolve();
  if (customElements.get('math-field')) return Promise.resolve();
  mathliveRequest ??= import('../../vendor/mathlive/mathlive.min.mjs');
  return mathliveRequest;
}

/** Static rendering avoids editor asset discovery and shadow DOM in capture frames. */
function useCaptureMath(latex: string) {
  const capture = typeof window !== 'undefined' && !!Reflect.get(window, '__SHUKU_CAPTURE_PIXELS__');
  const [markup, setMarkup] = useState<string>();
  useEffect(() => {
    if (!capture) return;
    let active = true;
    staticMathRequest ??= import('../../vendor/mathlive/mathlive-ssr.min.mjs');
    void staticMathRequest.then(module => {
      // MathML conversion drops textcolor styles. Static HTML uses MathLive's
      // normal layout and colors, with local CSS/fonts supplied by bootstrap.
      const html = module.convertLatexToMarkup(latex);
      if (active) setMarkup(html);
    }).catch(() => { /* Leave capture unready instead of omitting a formula. */ });
    return () => { active = false; };
  }, [capture, latex]);
  return {capture, markup};
}

export interface MathFormulaTermProps extends Omit<HTMLAttributes<HTMLSpanElement>, 'title'> {
  latex: string;
  tooltip: ReactNode;
  ariaLabel?: string;
  tone?: 'default' | 'warm';
  tooltipVariant?: 'bodySmall' | 'body';
  tooltipPlacement?: 'bottom' | 'top';
}

export interface MathFormulaBlockProps extends HTMLAttributes<HTMLDivElement> {
  ariaLabel?: string;
  children: ReactNode;
  /** Keep formula semantics and explanations without the surrounding panel. */
  appearance?: 'panel' | 'plain';
}

export function MathFormulaTerm({ latex, tooltip, ariaLabel, tone = 'default', tooltipVariant = 'bodySmall', tooltipPlacement = 'bottom', className, ...props }: MathFormulaTermProps) {
  const tooltipText = typeof tooltip === 'string' ? tooltip : String(tooltip ?? '');
  const fieldRef = useRef<MathFieldElement | null>(null);
  const {capture, markup} = useCaptureMath(latex);

  useEffect(() => {
    if (capture) return;
    let active = true;
    ensureMathlive()
      .then(() => {
        if (!active || !fieldRef.current) return;
        fieldRef.current.value = latex;
        fieldRef.current.readOnly = true;
        fieldRef.current.virtualKeyboardMode = 'manual';
      })
      .catch(() => {
        document.documentElement.classList.add('dl-mathlive-unavailable');
      });
    return () => { active = false; };
  }, [latex, capture]);

  return (
    <span
      {...props}
      className={classNames('math-formula-term', tone === 'warm' && 'math-formula-term--warm', tooltipVariant === 'body' && 'math-formula-term--tooltip-body', tooltipPlacement === 'top' && 'math-formula-term--tooltip-top', className)}
      tabIndex={props.tabIndex ?? 0}
      data-tooltip={tooltipText}
      aria-label={ariaLabel ?? tooltipText}
    >
      {capture ? <span data-capture-ready={markup ? undefined : 'false'} dangerouslySetInnerHTML={{__html: markup || ''}}/> : <math-field ref={fieldRef} read-only="true" virtual-keyboard-mode="manual" data-latex={latex} aria-hidden="true">
        {latex}
      </math-field>}
    </span>
  );
}

export function MathFormulaStatic({ latex, className, ...props }: { latex: string; className?: string } & HTMLAttributes<HTMLSpanElement>) {
  const fieldRef = useRef<MathFieldElement | null>(null);
  const {capture, markup} = useCaptureMath(latex);

  useEffect(() => {
    if (capture) return;
    let active = true;
    ensureMathlive()
      .then(() => {
        if (!active || !fieldRef.current) return;
        fieldRef.current.value = latex;
        fieldRef.current.readOnly = true;
        fieldRef.current.virtualKeyboardMode = 'manual';
      })
      .catch(() => {
        document.documentElement.classList.add('dl-mathlive-unavailable');
      });
    return () => { active = false; };
  }, [latex, capture]);

  return (
    <span {...props} className={classNames('math-formula-static', className)}>
      {capture ? <span data-capture-ready={markup ? undefined : 'false'} dangerouslySetInnerHTML={{__html: markup || ''}}/> : <math-field ref={fieldRef} read-only="true" virtual-keyboard-mode="manual" data-latex={latex} aria-hidden="true">
        {latex}
      </math-field>}
    </span>
  );
}

export function MathFormulaBlock({ ariaLabel, children, appearance = 'panel', className, ...props }: MathFormulaBlockProps) {
  return (
    <div className={classNames(appearance === 'panel' && 'edu-formula-block', 'math-formula-block', appearance === 'plain' && 'math-formula-block--plain', className)} {...props}>
      <div className="math-formula" aria-label={ariaLabel}>{children}</div>
    </div>
  );
}
