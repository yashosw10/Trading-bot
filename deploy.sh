#!/bin/bash
set -e

echo "🚀 Preparing Trading Bot for deployment..."

# 1. Ensure database files exist so Docker mounts them as files, not directories
echo "📦 Initializing SQLite database files..."
touch database.db history.db paper_trading.db bot.log

# 2. Check for .env file
if [ ! -f .env ]; then
    echo "⚠️  .env file not found. Creating a template..."
    cat << 'EOF' > .env
COINDCX_API_KEY=
COINDCX_API_SECRET=
API_SECRET_KEY=
API_KEY=
GEMINI_API_KEY=
JWT_SECRET=
MASTER_ENCRYPTION_KEY=
EOF
    echo "❌ Please fill out the .env file with your API keys and run ./deploy.sh again."
    exit 1
fi

# 3. Ensure deployment scripts have correct permissions
chmod +x quant_engine_cpp/quant_math.exe 2>/dev/null || true

# 4. Build and deploy
echo "🐳 Building and starting Docker containers..."
sudo docker compose up -d --build

echo "✅ Deployment complete! The bot is running in the background."
echo "🔍 To view backend logs: sudo docker compose logs -f backend"
echo "🔍 To view frontend logs: sudo docker compose logs -f frontend"
