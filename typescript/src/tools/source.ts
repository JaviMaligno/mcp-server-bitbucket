/**
 * Source browsing and code search tools for Bitbucket MCP Server
 */

import { Tool } from '@modelcontextprotocol/sdk/types.js';
import { z } from 'zod/v4';
import { getClient } from '../client.js';
import { validateLimit } from '../utils.js';

const codeSearchInput = z.strictObject({
  search_term: z.string().max(1024).regex(/\S/).describe('Non-blank text to search for in code'),
  repo_slug: z.string().regex(/\S/).optional().describe('Exact repository slug'),
  path: z.string().regex(/\S/).optional().describe('File path or glob such as src/*.ts, matched against the full repository-relative path'),
  language: z.string().regex(/\S/).optional().describe('Bitbucket language name, such as python'),
  limit: z.number().int().min(1).max(100).default(20).describe('Maximum results per page'),
  request_id: z.string().regex(/\S/).optional().describe('Previous page request_id, required with cursor'),
  cursor: z.string().regex(/\S/).optional().describe('Previous page next_cursor, required with request_id'),
});

export const definitions: Tool[] = [
  {
    name: 'search_code',
    description: 'Search code across default branches in the configured Bitbucket workspace. Returns matching files and line snippets. For another page, pass request_id and next_cursor as cursor, with the same search term and filters.',
    inputSchema: z.toJSONSchema(codeSearchInput, { io: 'input' }) as Tool['inputSchema'],
    annotations: { readOnlyHint: true },
  },
  {
    name: 'get_file_content',
    description: 'Get the content of a file from a repository. Read file contents without cloning.',
    inputSchema: {
      type: 'object',
      properties: {
        repo_slug: { type: 'string', description: 'Repository slug' },
        path: { type: 'string', description: 'File path (e.g., "src/main.py", "README.md")' },
        ref: { type: 'string', description: 'Branch, tag, or commit hash (default: "main")', default: 'main' },
      },
      required: ['repo_slug', 'path'],
    },
  },
  {
    name: 'get_file_history',
    description: 'List file-history paths and full commit hashes at a branch, tag or SHA. Use get_commit for author, message and date. Follow next_cursor for older changes.',
    inputSchema: {
      type: 'object',
      properties: {
        repo_slug: { type: 'string' }, path: { type: 'string' }, ref: { type: 'string', default: 'main' },
        limit: { type: 'integer', minimum: 1, maximum: 100, default: 20 },
        cursor: { type: 'string', description: 'Opaque next_cursor; retains page size and filters' },
      },
      required: ['repo_slug', 'path'],
    },
  },
  {
    name: 'list_directory',
    description: 'List contents of a directory in a repository. Browse repository structure without cloning.',
    inputSchema: {
      type: 'object',
      properties: {
        repo_slug: { type: 'string', description: 'Repository slug' },
        path: { type: 'string', description: 'Directory path (empty string for root)', default: '' },
        ref: { type: 'string', description: 'Branch, tag, or commit hash (default: "main")', default: 'main' },
        limit: { type: 'number', description: 'Maximum entries (default: 100)', default: 100 },
      },
      required: ['repo_slug'],
    },
  },
];

export const handlers: Record<string, (args: Record<string, unknown>) => Promise<Record<string, unknown>>> = {
  search_code: async (args) => {
    const { search_term, ...options } = codeSearchInput.parse(args);
    return getClient().searchCode(search_term, options);
  },

  get_file_content: async (args) => {
    const client = getClient();
    const ref = (args.ref as string) || 'main';
    const content = await client.getFileContent(args.repo_slug as string, args.path as string, ref);
    
    if (content === null) {
      return { error: `File '${args.path}' not found at ref '${ref}'` };
    }

    return {
      path: args.path,
      ref,
      content,
      size: content.length,
    };
  },

  get_file_history: async (args) => {
    const page = await getClient().getFileHistory(args.repo_slug as string, args.path as string, (args.ref as string) || 'main', {
      limit: validateLimit((args.limit as number) ?? 20), cursor: args.cursor as string,
    });
    return {
      history: page.values.map(entry => ({ path: entry.path, commit: { hash: entry.commit.hash } })),
      has_more: page.has_more, next_cursor: page.next_cursor,
    };
  },

  list_directory: async (args) => {
    const client = getClient();
    const ref = (args.ref as string) || 'main';
    const path = (args.path as string) || '';
    
    const entries = await client.listDirectory(args.repo_slug as string, path, {
      ref,
      limit: validateLimit((args.limit as number) || 100),
    });

    return {
      path: path || '/',
      ref,
      entries: entries.map(e => ({
        path: e.path,
        type: e.type === 'commit_directory' ? 'directory' : 'file',
        size: e.size,
      })),
    };
  },
};

