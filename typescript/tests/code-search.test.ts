import axios, { type InternalAxiosRequestConfig } from 'axios';
import { expect, it, vi } from 'vitest';
import { resetClient } from '../src/client.js';
import { resetSettings } from '../src/settings.js';
import { handleToolCall, toolDefinitions } from '../src/tools/index.js';

it('advertises workspace code search and follows the API continuation protocol', async () => {
  vi.stubEnv('BITBUCKET_WORKSPACE', 'test-workspace');
  vi.stubEnv('BITBUCKET_EMAIL', 'test@example.com');
  vi.stubEnv('BITBUCKET_API_TOKEN', 'test-token');
  vi.stubEnv('BITBUCKET_AUTH_TYPE', 'basic');
  resetClient();
  resetSettings();

  const originalAdapter = axios.defaults.adapter;
  const endpoint = 'https://api.bitbucket.org/2.0/workspaces/test-workspace/codesearch';
  const matches = [{
    path: 'src/main.ts',
    version: 'a'.repeat(40),
    matched_chunks: [{ source_code: 'console.log(value)', matched_line_numbers: [7] }],
  }];
  const adapter = vi.fn(async (config: InternalAxiosRequestConfig) => ({
    status: 200, statusText: 'OK', headers: {}, config,
    data: JSON.parse(config.data).request_id
      ? { id: 'page-2', pagination: { has_more: false }, metadata: { total_count: 0 } }
      : { id: 'page-1', pagination: { has_more: true, next_cursor: 'next-page' },
          metadata: { total_count: 2 }, matched_files: [{ ...matches[0], unstable_field: 'ignored' }] },
  }));
  axios.defaults.adapter = adapter;

  try {
    expect(toolDefinitions.find(tool => tool.name === 'search_code')).toMatchObject({
      inputSchema: { type: 'object', required: ['search_term'] },
      annotations: { readOnlyHint: true },
    });
    const args = { search_term: '"console.log(value)"', repo_slug: 'my-repo', limit: 1 };
    const first = await handleToolCall('search_code', args);
    expect(first).toMatchObject({
      matched_files: matches, request_id: 'page-1', has_more: true, next_cursor: 'next-page', total_count: 2,
    });
    expect(first.matched_files).not.toContainEqual(expect.objectContaining({ unstable_field: 'ignored' }));

    const payload = {
      query: { search_term: args.search_term, filters: { attribute: 'repository', eq: 'my-repo' } },
      config: { max_results: 1 },
    };
    const [[request]] = adapter.mock.calls;
    expect(request.method).toBe('post');
    expect(axios.getUri(request)).toBe(endpoint);
    expect(JSON.parse(request.data)).toEqual(payload);

    const second = await handleToolCall('search_code', { ...args, request_id: first.request_id, cursor: first.next_cursor });
    expect(second).toEqual({ repositories: [], matched_files: [], request_id: 'page-2', has_more: false, next_cursor: null });
    expect(JSON.parse(adapter.mock.calls[1][0].data)).toEqual({
      ...payload, request_id: 'page-1', pagination: { next_cursor: 'next-page' },
    });

    await expect(handleToolCall('search_code', { ...args, cursor: 'next-page' })).rejects.toThrow('must be supplied together');
    await expect(handleToolCall('search_code', { search_term: ' ' })).rejects.toThrow();
    expect(adapter).toHaveBeenCalledTimes(2);
  } finally {
    axios.defaults.adapter = originalAdapter;
    vi.unstubAllEnvs();
    resetClient();
    resetSettings();
  }
});
