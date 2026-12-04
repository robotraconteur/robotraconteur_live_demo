import type { Contents } from '@jupyterlab/services';

const TEXT_EXTENSIONS = new Set([
  'py', 'txt', 'md', 'json', 'csv', 'tsv', 'robdef', 'yml', 'yaml', 'xml', 'html', 'htm', 'js', 'ts', 'css',
  'sh', 'cfg', 'ini', 'toml', 'urdf', 'sdf', 'svg', 'log', 'rst', 'c', 'cpp', 'h', 'hpp', 'm'
]);
const MAX_FILES = 500;
const MAX_SIZE = 20 * 1024 * 1024;

function isText(path: string): boolean {
  const ext = path.split('.').pop()!.toLowerCase();
  return TEXT_EXTENSIONS.has(ext);
}

function textToBase64(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let bin = '';
  for (let i = 0; i < bytes.length; i += 0x8000) {
    bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  }
  return btoa(bin);
}

function base64ToText(data: string): string {
  const bin = atob(data);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) {
    bytes[i] = bin.charCodeAt(i);
  }
  return new TextDecoder().decode(bytes);
}

function join(dir: string, rel: string): string {
  return dir ? `${dir}/${rel}` : rel;
}

/**
 * Two-way sync between the JupyterLite file browser (the notebook's directory) and the guest work directory
 * (/root/work), so Python in the sandbox can read files the user uploads or edits, and files it writes show up in
 * the file browser. Notebooks themselves are not copied.
 */
export class FileSync {
  constructor(contents: Contents.IManager, location: string) {
    this._contents = contents;
    this._location = location || '';
  }

  /** Push new or changed browser files to the guest */
  async push(client: any): Promise<void> {
    const files: Contents.IModel[] = [];
    await this._walk(this._location, files);
    let pushed = false;
    for (const f of files) {
      const rel = this._location ? f.path.slice(this._location.length + 1) : f.path;
      if (this._browserState.get(rel) === f.last_modified) {
        continue;
      }
      try {
        const model = await this._contents.get(f.path, { content: true, format: 'base64', type: 'file' });
        let data: string = model.content as string;
        if (model.format !== 'base64') {
          data = textToBase64(typeof data === 'string' ? data : JSON.stringify(data));
        }
        const mtime = Date.parse(f.last_modified) / 1000;
        await client.putFile(rel, data, isNaN(mtime) ? undefined : mtime);
        this._browserState.set(rel, f.last_modified);
        pushed = true;
      } catch (e) {
        console.warn('rr-v86-kernel: could not copy file to the sandbox', f.path, e);
      }
    }
    if (pushed || !this._baseline) {
      await this._snapshotGuest(client);
    }
  }

  /** Pull files the guest created or changed into the file browser */
  async pull(client: any): Promise<void> {
    let listing: [string, number, number][];
    try {
      listing = await client.listFiles();
    } catch (e) {
      console.warn('rr-v86-kernel: could not list sandbox files', e);
      return;
    }
    for (const [rel, mtime, size] of listing.slice(0, MAX_FILES)) {
      const key = `${mtime}:${size}`;
      if (this._guestState.get(rel) === key || rel.endsWith('.ipynb') || size > MAX_SIZE) {
        continue;
      }
      try {
        const data: string = await client.getFile(rel);
        const path = join(this._location, rel);
        await this._ensureDirs(path);
        const text = isText(rel);
        const model = await this._contents.save(path, {
          type: 'file',
          format: text ? 'text' : 'base64',
          content: text ? base64ToText(data) : data
        });
        this._guestState.set(rel, key);
        this._browserState.set(rel, model.last_modified);
      } catch (e) {
        console.warn('rr-v86-kernel: could not copy file from the sandbox', rel, e);
      }
    }
  }

  private async _snapshotGuest(client: any): Promise<void> {
    try {
      const listing: [string, number, number][] = await client.listFiles();
      for (const [rel, mtime, size] of listing) {
        this._guestState.set(rel, `${mtime}:${size}`);
      }
      this._baseline = true;
    } catch (e) {
      console.warn('rr-v86-kernel: could not list sandbox files', e);
    }
  }

  private async _walk(dir: string, out: Contents.IModel[]): Promise<void> {
    if (out.length >= MAX_FILES) {
      return;
    }
    let model: Contents.IModel;
    try {
      model = await this._contents.get(dir, { content: true });
    } catch (e) {
      return;
    }
    for (const item of (model.content as Contents.IModel[]) || []) {
      if (item.name.startsWith('.')) {
        continue;
      }
      if (item.type === 'directory') {
        await this._walk(item.path, out);
      } else if (item.type === 'file' && (item.size === undefined || item.size === null || item.size <= MAX_SIZE)) {
        out.push(item);
      }
      if (out.length >= MAX_FILES) {
        return;
      }
    }
  }

  private async _ensureDirs(path: string): Promise<void> {
    const parts = path.split('/').slice(0, -1);
    let cur = '';
    for (const p of parts) {
      cur = cur ? `${cur}/${p}` : p;
      try {
        await this._contents.get(cur, { content: false });
      } catch (e) {
        await this._contents.save(cur, { type: 'directory' });
      }
    }
  }

  private _contents: Contents.IManager;
  private _location: string;
  private _browserState = new Map<string, string>();
  private _guestState = new Map<string, string>();
  private _baseline = false;
}
