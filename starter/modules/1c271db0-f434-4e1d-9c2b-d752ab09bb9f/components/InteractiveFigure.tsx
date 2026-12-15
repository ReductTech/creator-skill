import type {ReactNode} from 'react';

type InteractiveFigureProps = {
  label: string;
  children: ReactNode;
  controls: ReactNode;
  result: ReactNode;
};

/** The page owns state. Keep controls outside the live region so focus survives updates. */
export function InteractiveFigure({label, children, controls, result}: InteractiveFigureProps) {
  return (
    <section aria-label={label} style={{
      display: 'grid', gridTemplateColumns: 'minmax(0, 2fr) minmax(0, 1fr)',
      alignItems: 'center', gap: 80, minHeight: 450,
    }}>
      <div>{children}</div>
      <div style={{display: 'grid', gap: 24}}>
        {controls}
        <div role="status" aria-atomic="true" style={{display: 'grid', gap: 24}}>
          {result}
        </div>
      </div>
    </section>
  );
}
