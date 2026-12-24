import { test, expect, type Page } from '@playwright/test';

function eventStream(...events: object[]) {
  return {
    contentType: 'text/event-stream',
    body: events.map(event => `data: ${JSON.stringify(event)}\n\n`).join(''),
  };
}

async function loadMockModel(page: Page) {
  await page.route('**/api/model/analyze', route => route.fulfill({
    json: {
      status: 'success',
      analysis: {
        model_name: 'Example model', model_id: 'example-model',
        num_params: 1000, trainable_params: 0, size_mb: 1,
        layer_types: { Architecture: 'Example', Quantization: 'F32', Format: 'Safetensors' },
      },
    },
  }));
  await page.getByPlaceholder(/safetensors/).fill('model.safetensors');
  await page.getByRole('button', { name: 'Inspect Model' }).click();
  await expect(page.getByText('Total Parameters')).toBeVisible({ timeout: 10000 });
}

test.describe('Model Hub Functional Validation', () => {
  test.beforeEach(async ({ page }) => {
    await page.route('**/api/system', route => route.fulfill({ json: { profile: null } }));
    await page.goto('/model');
  });

  test('should allow switching between hub tabs', async ({ page }) => {
    // Start at Inspect
    await expect(page.getByText('Model Filesystem Path')).toBeVisible();

    // Switch to Diagnostic
    await page.getByRole('button', { name: 'Diagnostic' }).click();
    // Since no model is loaded, it should show "No Model Loaded"
    await expect(page.getByRole('heading', { name: 'No Model Loaded' })).toBeVisible();

    // Switch to Tuner
    await page.getByRole('button', { name: 'Tuner' }).click();
    await expect(page.getByRole('heading', { name: 'Connect a runtime model' })).toBeVisible();
  });

  test('diagnostic path should run successfully with mock model', async ({ page }) => {
    await page.route('**/api/diagnose/custom/stream', route => route.fulfill(eventStream(
      { status: 'analyzing' },
      {
        status: 'complete',
        findings: [{ type: 'dtype_inefficiency', severity: 'warning', message: 'Model contains float32 parameters.' }],
      },
    )));
    // 1. Load a model first
    await loadMockModel(page);

    // 2. Go to Diagnostic
    await page.getByRole('button', { name: 'Diagnostic' }).click();
    await expect(page.getByRole('heading', { name: 'Model Diagnostic' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Initiate Scan' })).toBeEnabled();

    // 3. Start Scan
    await page.getByRole('button', { name: 'Initiate Scan' }).click();
    
    // Wait for completion (don't strictly wait for 'Scanning Layers...' as it might be too fast)
    await expect(page.getByText('Scan Results for')).toBeVisible({ timeout: 15000 });
    await expect(page.getByText(/Model contains float32 parameters/i)).toBeVisible();
  });

  test('tuner path should show measured throughput', async ({ page }) => {
    const model = {
      model_name: 'Example runtime model', model_id: 'example-model', is_external: true,
      num_params: 1000, trainable_params: 0, size_mb: 1,
      layer_types: { Architecture: 'Example', Quantization: 'F32', Format: 'Safetensors' },
    };
    await page.route('**/api/lmstudio/sync', route => route.fulfill({ json: { analysis: model } }));
    await page.route('**/api/lmstudio/models*', route => route.fulfill({ json: { models: [model] } }));
    await page.route('**/api/tune/runtime/stream', route => route.fulfill(eventStream(
      { status: 'progress', message: 'Generated 48 tokens in 2.00 seconds.' },
      { status: 'complete', mode: 'benchmark', samples: [
        { test: 'single', concurrency: 1, output_tokens: 24, elapsed_seconds: 2, tokens_per_second: 12, time_to_first_token_seconds: 0.1, combined_tokens_per_second: 12 },
        { test: 'concurrent', concurrency: 2, output_tokens: 48, elapsed_seconds: 2, tokens_per_second: 13, time_to_first_token_seconds: 0.2, combined_tokens_per_second: 24 },
      ] },
    )));
    await page.getByRole('button', { name: 'Client Bridge' }).click();
    await page.getByRole('button', { name: 'Sync Active Model' }).click();
    await expect(page.getByText('Total Parameters')).toBeVisible();
    await page.getByRole('button', { name: 'Tuner' }).click();
    await expect(page.getByRole('heading', { name: 'Runtime Benchmark' })).toBeVisible();
    await page.getByRole('button', { name: 'Run Benchmark' }).click();
    await expect(page.getByText('12.0 tok/s', { exact: true })).toBeVisible();
    await expect(page.getByText('24.0 tok/s combined', { exact: true })).toBeVisible();
  });
});
