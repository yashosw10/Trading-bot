const fs = require('fs');
const path = require('path');
const https = require('https');

const outDir = path.join(__dirname, 'public', 'icons');
const MANIFEST_URL = 'https://cdn.jsdelivr.net/gh/atomiclabs/cryptocurrency-icons@1a63530be6e374711a8554f31b17e4cb92c25fa5/manifest.json';
const BASE_URL = 'https://cdn.jsdelivr.net/gh/atomiclabs/cryptocurrency-icons@1a63530be6e374711a8554f31b17e4cb92c25fa5/svg/color/';

if (!fs.existsSync(outDir)) {
  fs.mkdirSync(outDir, { recursive: true });
}

async function fetchManifest() {
  return new Promise((resolve, reject) => {
    https.get(MANIFEST_URL, (res) => {
      let data = '';
      res.on('data', chunk => data += chunk);
      res.on('end', () => {
        try {
          resolve(JSON.parse(data));
        } catch (e) {
          reject(e);
        }
      });
    }).on('error', reject);
  });
}

async function download(url, dest) {
  return new Promise((resolve) => {
    if (fs.existsSync(dest)) {
      resolve(); // Skip if already downloaded
      return;
    }
    const file = fs.createWriteStream(dest);
    https.get(url, (response) => {
      if (response.statusCode === 200) {
        response.pipe(file);
        file.on('finish', () => {
          file.close(resolve);
        });
      } else {
        fs.unlink(dest, () => {});
        resolve(); // skip if not found
      }
    }).on('error', () => {
      fs.unlink(dest, () => {});
      resolve();
    });
  });
}

async function main() {
  console.log('Fetching icon manifest...');
  let manifest = [];
  try {
    manifest = await fetchManifest();
  } catch (err) {
    console.error('Failed to fetch manifest:', err);
    return;
  }
  
  // Also include a few fallbacks manually in case they are missing in manifest but exist in repo
  const symbols = Array.from(new Set(manifest.map(item => item.symbol.toLowerCase())));
  console.log(`Found ${symbols.length} unique icons. Downloading...`);
  
  // Download in batches to avoid overwhelming network/socket limits
  const BATCH_SIZE = 50;
  for (let i = 0; i < symbols.length; i += BATCH_SIZE) {
    const batch = symbols.slice(i, i + BATCH_SIZE);
    await Promise.all(batch.map(sym => {
      const url = `${BASE_URL}${sym}.svg`;
      const dest = path.join(outDir, `${sym}.svg`);
      return download(url, dest);
    }));
    process.stdout.write(`\rDownloaded ${Math.min(i + BATCH_SIZE, symbols.length)} / ${symbols.length}`);
  }
  
  console.log("\nDone downloading all icons.");
}

main();
