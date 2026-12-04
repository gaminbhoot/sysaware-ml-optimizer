import { test, expect } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.route('**/api/lmstudio/models*', route => route.fulfill({
    json: { models: [{ model_id: 'fixture', model_name: 'Fixture', loaded: true }] },
  }));
  await page.goto('/prompt');
});

test('sends saved system instructions with the first chat message', async ({ page }) => {
  await page.route('**/api/chat/stream', route => route.fulfill({
    contentType: 'text/event-stream',
    body: 'data: {"content":"Fixture chat response"}\n\ndata: {"status":"done"}\n\n',
  }));
  await page.getByRole('button', { name: 'Open Chat' }).click();
  await page.getByTitle('System Instructions').click();
  await page.getByPlaceholder(/CUDA engineer/).fill('Use concise responses.');
  await page.getByRole('button', { name: /save/i }).click();
  await page.getByPlaceholder('Ask SysAware').fill('What is VRAM?');

  const sent = page.waitForRequest('**/api/chat/stream');
  await page.getByRole('button', { name: 'Send Message' }).click();
  expect((await sent).postDataJSON().messages).toEqual([
    { role: 'system', content: 'Use concise responses.' },
    { role: 'user', content: 'What is VRAM?' },
  ]);
  await expect(page.getByText('Fixture chat response')).toBeVisible();
});

test('toggles the conversation sidebar and returns to the lab', async ({ page }) => {
  await page.getByRole('button', { name: 'Open Chat' }).click();
  await expect(page.getByTitle('New Conversation')).toBeVisible();
  await page.getByTitle('Toggle sidebar').click();
  await expect(page.getByTitle('New Conversation')).toBeHidden();
  await page.getByTitle('Close Chat').click();
  await expect(page.getByRole('button', { name: 'Optimize Flow' })).toBeVisible();
});

test('shows the optimization error and keeps the original prompt on failure', async ({ page }) => {
  await page.route('**/api/prompt/optimize', route => route.fulfill({
    status: 503,
    json: { detail: 'Optimizer unavailable' },
  }));
  const input = page.getByPlaceholder('Enter a prompt to analyze and optimize...');
  await input.fill('Test this prompt.');
  await page.getByRole('button', { name: 'Optimize Flow' }).click();
  await expect(page.getByText('Optimizer unavailable')).toBeVisible();
  await expect(input).toHaveValue('Test this prompt.');
  await expect(page.getByRole('button', { name: 'Inject to Chat' })).toBeHidden();
});

test('keeps the typed prompt when entering Prompt Lab from Model Hub', async ({ page }) => {
  await page.route('**/api/prompt/optimize', route => route.fulfill({
    json: { status: 'success', result: { optimized_prompt: 'Summarize the results.', removed_words: [] } },
  }));
  await page.goto('/model');
  await page.getByRole('link', { name: 'Prompts', exact: true }).click();
  await page.getByPlaceholder('Enter a prompt to analyze and optimize...').fill('Please summarize the results.');
  const request = page.waitForRequest('**/api/prompt/optimize');
  await page.getByRole('button', { name: 'Optimize Flow' }).click();
  expect((await request).postDataJSON().prompt).toBe('Please summarize the results.');
  await expect(page.getByRole('button', { name: 'Inject to Chat' })).toBeVisible();
});
