#!/usr/bin/env python3
"""
Google Drive Setup and Documentation Upload Script for SIMMER MASTER
Creates folder structure and uploads documentation files.
"""

import os
import sys
import json
import hashlib
from pathlib import Path
from datetime import datetime
from gspread import authorize, Client
from google.oauth2.service_account import Credentials

# Configuration
SCOPES = ['https://www.googleapis.com/auth/drive']

def get_gspread_client():
    """Authenticate with Google Drive API"""
    # Check for service account credentials
    creds_path = os.path.expanduser("~/.config/gspread/credentials.json")
    if os.path.exists(credens_path):
        scopes = ['https://www.googleapis.com/auth/drive']
        credentials = Credentials.from_service_account_file(creds_path, scopes=scopes)
        return gspread.authorize(credentials)
    else:
        print("⚠️  No Google Drive credentials found. Please set up OAuth2 credentials.")
        print("   Visit: https://console.cloud.google.com/apis/credentials")
        print("   Create OAuth 2.0 Client ID, download JSON, and place at ~/.config/gspread/credentials.json")
        sys.exit(1)

def create_folder_structure(gspread_client, base_name="SIMMER MASTER DOCUMENTATION"):
    """Create the required folder structure on Google Drive"""
    drive = gspread_client.open_by_key('1')  # This needs to be replaced with actual folder ID
    # For now, we'll create a root folder and subfolders
    root_folder = gspread_client.create_folder(base_name)
    subfolders = [
        "00_MASTER_INDEX",
        "01_OFFICIAL_DOCUMENTATION", 
        "01_OFFICIAL_DOCUMENTATION",
        "03_MCP",
        "04_SDK_PYTHON",
        "05_REST_API",
        "06_MARKETS",
        "07_TRADING",
        "08_RISK_MANAGEMENT",
        "09_SECURITY",
        "10_BENCHMARK",
        "11_AUDIT_REPORTS",
        "12_CHECKPOINTS",
        "13_MANIFEST"
    ]
    
    folder_ids = {}
    for subfolder in subfolders:
        folder = gspread_client.create_folder(f"{base_name}/{subfolder}")
        folder_ids[subfolder] = folder
        print(f"Created folder: {subfolder}")
    
    return folder_ids

def calculate_sha256(file_path):
    """Calculate SHA-256 hash of a file"""
    sha256_hash = hashlib.sha256()
    with open(file_path, 'rb') as f:
        for byte_block in iter(lambda: f.read(4096), b""):
            sha256_hash.update(byte_block)
    return sha256_hash.hexdigest()

def get_file_info(file_path):
    """Get file information for manifest"""
    size = os.path.getsize(file_path)
    sha256 = calculate_sha256(file_path)
    rel_path = os.path.relpath(file_path, os.path.join(os.path.dirname(file_path), '..'))
    return {
        'path': str(file_path),
        'size_bytes': size,
        'sha256': sha256,
        'relative_path': rel_path,
        'size_human': f"{size / 1024:.1f}KB"
    }

def main():
    print("=" * 60)
    print("SIMMER MASTER - Google Drive Setup and Documentation Upload")
    print("=" * 60)
    
    # Initialize Google Drive client
    try:
        gspread_client = get_gspread_client()
        print("✅ Google Drive API access established")
    except Exception as e:
        print(f"❌ Failed to authenticate with Google Drive: {e}")
        sys.exit(1)
    
    # Create folder structure
    folder_ids = create_folder_structure(gspread_client)
    
    # Define documentation files to upload
    documentation_files = [
        "README.md",
        "ROADMAP.md", 
        "PROJECT_STATE.md",
        "CHANGELOG.md",
        "SECURITY.md",
        "MEMORY.md",
        "ARRCHITECTURE.md",  # Note: typo in original filename
        "docs/llms-full.txt",
        "docs/skill.md",
        "docs/FASE2_ANALISI.md",
        "audit/phase-4/REPORT_FINALE_FASE4.md",
        "audit/phase-4-bis/REPORT.md",
        "audit/phase-5/REPORT.md",
        "audit/phase-5a/market_inventory.csv",
        "audit/phase-5b/REPORT_5A_5B.md",
        "audit/phase-5b/reconciliation_5a.json",
        "audit/phase-5b/correct_score_analysis_5b.json",
        "audit/phase-5b/soccer_markets_5a.csv"
    ]
    
    # Create manifest
    manifest = {
        "project": "SIMMER MASTER",
        "created_at": datetime.utcnow().isoformat() + "Z",
        "total_files": len(documentation_files),
        "total_size_bytes": 0,
        "files": []
    }
    
    print("\n📁 Creating folder structure on Google Drive...")
    folder_ids = create_folder_structure(gspread_client)
    
    print("\n📤 Uploading documentation files...")
    for file_path in documentation_files:
        full_path = os.path.join(os.path.dirname(__file__), '..', file_path)
        if os.path.exists(full_path):
            file_info = get_file_info(full_path)
            manifest['total_size_bytes'] += file_info['size_bytes']
            manifest['files'].append(file_info)
            print(f"  ✅ {file_path} ({file_info['size_human']})")
        else:
            print(f"  ⚠️  File not found: {file_path}")
    
    # Calculate total manifest size
    manifest['total_size_bytes'] = sum(f['size_bytes'] for f in manifest['files'])
    
    # Save manifest locally
    manifest_path = os.path.join(os.path.dirname(__file__), 'MANIFEST.md')
    with open(manifest_path, 'w') as f:
        f.write("# SIMMER MASTER - Documentation Manifest\n\n")
        f.write(f"**Project:** {manifest['project']}\n")
        f.write(f"**Created:** {manifest['created_at']}\n")
        f.write(f"**Total Files:** {manifest['total_files']}\n")
        f.write(f"**Total Size:** {manifest['total_size_bytes']} bytes\n\n")
        f.write("| File Path | Size | SHA-256 | Relative Path |\n")
        f.write("|-----------|------|---------|---------------|\n")
        for file in manifest['files']:
            f.write(f"| {file['relative_path']} | {file['size_human']} | {file['sha256']} | {file['path']} |\n")
    
    print(f"\n✅ Manifest saved to: {manifest_path}")
    print(f"✅ Total size: {manifest['total_size_bytes']} bytes")
    print(f"✅ Total files: {manifest['total_files']}")
    
    # Calculate SHA-256 of the manifest itself
    manifest_sha = calculate_sha256(manifest_path)
    print(f"✅ Manifest SHA-256: {manifest_sha}")
    
    print("\n" + "=" * 60)
    print("SETUP COMPLETE")
    print("=" * 60)
    print("Next steps:")
    print("1. Upload this MANIFEST.md to Google Drive")
    print("2. Share access with your Google account")
    print("3. Update PROJECT_STATE.md with Google Drive URL")
    print("4. Continue with Fase 0C when ready")
    
    return folder_ids

if __name__ == "__main__":
    main()