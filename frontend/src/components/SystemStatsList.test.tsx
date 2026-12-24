import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { SystemStatsList } from './SystemStatsList';

it('shows placeholders on the first load and keeps known values during a refresh', () => {
  const { rerender } = render(<SystemStatsList loading systemProfile={null} />);
  expect(screen.getByRole('status', { name: 'Checking this computer' })).toBeInTheDocument();

  rerender(<SystemStatsList loading systemProfile={{ os: 'macOS' }} />);
  expect(screen.queryByRole('status')).not.toBeInTheDocument();
  expect(screen.getByText('macOS')).toBeInTheDocument();

  rerender(<SystemStatsList loading={false} systemProfile={null} />);
  expect(screen.getByText(/Failed to load telemetry/)).toBeInTheDocument();
});
