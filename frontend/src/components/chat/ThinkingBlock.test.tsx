import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { ThinkingBlock } from './ThinkingBlock';

it('stays closed while and after thinking until the user opens it', () => {
  const { rerender } = render(<ThinkingBlock thinking="Private steps" isThinking />);
  expect(screen.queryByText('Private steps')).not.toBeInTheDocument();
  rerender(<ThinkingBlock thinking="Private steps" isThinking={false} />);
  expect(screen.queryByText('Private steps')).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { expanded: false }));
  expect(screen.getByText('Private steps')).toBeInTheDocument();
});

it('is hidden when the model sent no thinking', () => {
  const { container } = render(<ThinkingBlock thinking={'\n\n'} isThinking={false} />);
  expect(container).toBeEmptyDOMElement();
});
