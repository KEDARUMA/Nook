<p align="right"><strong>English</strong> / <a href="README-ja.md">日本語</a></p>

# <img src="src/file_manager/ui/nook-app-icon-512.png" width="40" height="40" alt=""> Nook

[![License: MIT](https://img.shields.io/github/license/KEDARUMA/Nook)](LICENSE)
[![Latest version tag](https://img.shields.io/github/v/tag/KEDARUMA/Nook?sort=semver)](https://github.com/KEDARUMA/Nook/tags)
[![Windows / WSL 2](https://img.shields.io/badge/Windows-WSL%202-0078D4)](#system-requirements)

![Nook lets you browse and organize photos, videos, and comics on local and external drives, NAS, and Amazon S3 from a PC or phone](docs/images/nook-storage-hero-en.png)

Nook is a browser-based file manager for previewing and organizing large collections of photos, videos, e-books, and comics. It supports internal and external drives, NAS (SMB), and Amazon S3, and can find exact duplicates and similar content across tens of thousands of files.

[Watch the Nook demo on YouTube](https://youtu.be/47q1hHTLwo0)

**The server requires Windows, WSL 2, and a CUDA-capable NVIDIA graphics card with BF16 support.** You can browse and organize files from a PC or phone on the same LAN.

## Features

1. **Browse files.** Browse tens of thousands of photos, videos, e-books, and comics in a list or thumbnail grid. The 3×3 thumbnails show representative video scenes or pages so you can scan a file before opening it.
2. **Preview media.** View images and videos in place. Read EPUB, PDF, CBZ, CBR, and DRM-free AZW3 and MOBI in the built-in viewer, with single-page and two-page spread modes. Play through the current list in order or shuffle it.
3. **Manage files.** Copy, move, rename, delete, and tag files from the list or preview.
4. **Search names and content.** Search by file name or describe what you're looking for across images, videos, music and other audio files, and supported documents and e-books.
5. **Find similar files.** Use a supported file, such as a photo, video, or music track, as a reference to find similar content. Group similar images and videos and compare them in the preview.
6. **Remove duplicates.** Detect files with identical contents, review the candidates, and remove duplicates in bulk.
7. **Manage tags.** Apply tags to multiple files at once and combine tags to narrow the list. Set the text color and background pattern for each tag.
8. **Share search results.** Copy a URL to a search result or group of similar files and open it on another device that can reach the same server.
9. **Edit and repair videos.** Use Event trimmer to remove a time range from videos that match your reference. Nook can also split long videos and repair videos that won't play.
10. **Use a PC or phone.** Browse and organize files in a browser. On phones, open the toolbar menu for instructions on adding Nook to your home screen.
11. **Switch app languages.** Choose from 12 interface languages in Settings. Japanese is the default.

## System requirements

| Item | Requirement |
| --- | --- |
| Server PC | Windows with WSL 2. Nook uses a dedicated Ubuntu 24.04.5 distribution named `nook`. |
| GPU | A BF16-capable NVIDIA CUDA graphics card and a Windows NVIDIA driver that supports CUDA 12.8. WSL uses the Windows driver. |
| Storage | Put the repository on a local drive with a drive letter, such as `D:\Workshop\nook`. Allow space for the WSL virtual disk, models, and search data. |
| Supported storage | Folders on internal and external drives, NAS (SMB shares), and Amazon S3. Copying, moving, and deleting files require the corresponding permissions on the connected storage. |
| First-time setup | Internet access to download the Ubuntu image, Python dependencies, and models. |

Tested on Windows 11 (OS build 10.0.26200.9168), WSL 2.4.10, a GeForce RTX 3070 with 8 GB of VRAM, and NVIDIA driver 595.95.

## Setup and startup

### 1. Get Nook

On a Windows PC with Git installed, open PowerShell in the folder where you want to keep Nook and run the following commands.

```powershell
git clone https://github.com/KEDARUMA/Nook.git
cd Nook
```

### 2. Configure storage connections

Copy the [example configuration](nook.config.example.json) to `nook.config.json` in the repository root. Keep the entries for the storage types you use and edit their connection details.

```powershell
Copy-Item nook.config.example.json nook.config.json
```

Nook stores thumbnails locally by default at `/home/nook/runtime/file_ledger.thumbnails` in a standard installation. To store thumbnails in each source folder's `.thumb` directory, set `LOCAL_THUMBNAIL_CACHE` to `false` in `nook.config.json` and restart Nook.

List connections in display order under `STORAGE_CONNECTIONS`. Each `roots` entry has a `path` and a display `label`. For SMB, set `source` to the UNC path and `mount` to the WSL mount point, and use absolute WSL paths within the mount for the roots. Local roots accept absolute Windows or WSL paths. S3 uses the bucket and profile from the connection and mounts each bucket-relative prefix in `roots` (for example, `data/photos/`). An empty path mounts the whole bucket. Prefixes in the same bucket must not overlap. Git ignores `nook.config.json`. Legacy configuration files are still supported.

To add a local folder, a mounted SMB share, or an Amazon S3 bucket from the file manager, see [Storage connections](README-ja.md#ストレージを追加する).

### 3. Set up the dedicated WSL environment

Check WSL 2 and the GPU with `wsl.exe --version`, `wsl.exe --status`, and `nvidia-smi`. Run `wsl.exe --help` and check that `--install --from-file`, `--manage`, and `--cd` are available. Install the NVIDIA driver on Windows.

```powershell
& .\scripts\recreate.ps1 -RunSmokeTest
```

The script registers the dedicated `nook` distribution under `.wsl\nook\` and sets up Python, FFmpeg, EmbeddingGemma 2 and LanceDB for the file manager, and Jina and Qdrant for the standalone RAG CLI. If SMB shares are configured, the script adds them to `/etc/fstab` so they mount at startup. `-RunSmokeTest` checks text, image, and video indexing and search through the standalone CLI. If `nook` already exists, the script verifies its registered location before reusing it.

### 4. Open the file manager

```powershell
& .\scripts\start-file-manager.ps1
```

Open `http://localhost:8766/` in your browser and choose **Sync** from the toolbar's **⋮** menu. Sync reflects additions, changes, and deletions on connected storage in the file ledger and search index. It also indexes supported files that are already in the ledger and still need indexing. The sync result shows the path and reason for each failed file.

### 5. Open Nook on a phone or another PC

Run the following in an administrator PowerShell window. On another device on the same LAN, open the Windows PC's LAN URL printed by the script.

```powershell
& .\scripts\enable-lan-file-manager.ps1
```

The script sets up port forwarding and a firewall rule for the local subnet. The file manager has no login, so use it on a trusted LAN. To undo the setup, run `.\scripts\enable-lan-file-manager.ps1 -Remove`. To use a different port, pass the same `-Port` value to both the startup and LAN setup scripts.

## Menus and controls

### The ⋮ menu at the top right of the file list

![Items in the file list's top-right menu](docs/images/nook-toolbar-menu-en.png)

| Menu item | Action |
| --- | --- |
| Copy current URL | Copies the URL of the open folder, search result, or group of similar files. Open it on any device that can reach the same Nook server. |
| Sync | Reflects changes on connected storage in the ledger and search index and indexes supported files that are still missing. |
| Repair | Repairs selected videos in bulk, or eligible videos under the current folder. |
| Split videos longer than 10 minutes | Splits eligible long videos at scene boundaries. |
| Event trimmer | Removes a specified time range from videos that match a reference, with time measured from the start of each video. It overwrites the original files and updates the search index. |
| Remove exact duplicates | Finds files with identical contents and removes duplicates. |
| Group similar files | Groups similar images and videos so you can compare them. |
| Add to Home Screen | Shows how to add Nook to your phone's home screen. |
| Settings | Changes the interface language and other app settings. |

An Event trimmer preset stores a reference file, target folder, similarity threshold (default 0.99), and time range to remove. Nook indexes the reference if needed when the preset runs and cuts at keyframes without re-encoding. Stopping removes temporary files from edits that haven't been applied and lets index updates finish for files already overwritten.

### Right-click or open an item's ⋮ menu

Right-click a file or folder, or select **⋮** on its row or thumbnail. The available actions depend on the item type and the current view. Press Esc or click or tap outside either menu to close it.

![Actions in the right-click and per-item menus](docs/images/nook-file-menu-en.png)

| Menu item | Action |
| --- | --- |
| Edit tags | Adds or removes tags. Check multiple files and open this action on one of the checked files to edit their tags together. |
| Copy to destination / Move to destination | Copies or moves items to the chosen destination. Right-click or press and hold the action to choose from recent destinations. |
| Delete | Removes the selected item from its storage location without sending it to the Recycle Bin. |
| Rename | Changes a file or folder name. |
| Search for similar items | Uses a supported file as the reference for a similarity search. |
| Open the location folder | Opens the original folder from search results or a group of similar files. |
| Add folder | Creates a folder inside the selected folder. |
| View files on Windows / Open a folder in Windows | Opens File Explorer on the Windows PC running Nook. For a file, File Explorer opens its parent folder and selects it. |
| Details | Shows information such as size and last modified time. |
| Repair | Repairs an eligible video. You can also run it on several selected files. |

### File manager toolbar

![File manager toolbar icons for navigation, file operations, search, tags, bookmarks, and view modes](docs/images/nook-header-buttons-en.png)

| Button | Action |
| --- | --- |
| Sidebar | Opens or closes the folder tree. |
| Back | Returns to the previous location. |
| Copy to destination / Move to destination | Copies or moves the checked items to the chosen destination. Right-click or press and hold to open the destination history. |
| Make it a destination | Sets the current folder as the destination for copy or move. Right-click or press and hold to choose a recent destination. |
| Search | Searches file names or content by keyword. Use a supported file, such as a photo, video, or music track, as a reference to find similar content. |
| Filter by tag | Immediately shows files under the selected folder that have all checked tags. Clear all tags to return to the original list. |
| Bookmarks | Saves the current location and file selection so you can reopen them later. |
| Delete | Deletes checked items. Right-click or press and hold to delete the current folder. |
| View mode | Switches between list and 3×3 grid views. |
| Menu | Opens the top-right **⋮** menu. |

Run a search with no keywords or references to list every file under the target folder. From a content search result, you can open a video at the matching time or a PDF or comic archive at the matching page. Hover over a progress spinner on desktop or tap it on mobile to see how far the task has progressed.

### Preview controls

**Video**

![Controls at the top left, right side, center, and bottom of the video preview](docs/images/nook-video-buttons-en.png)

| Button | Action |
| --- | --- |
| Picture-in-picture | Opens the video in a small floating window in supported browsers. |
| Continuous playback / Toggle continuous playback | Turns continuous playback on or off and lets you choose between repeating one item, playing the list in order, and shuffling it. |
| Playback speed | Changes video playback speed. |
| Previous item / Next item | Opens the previous or next item in the list. |
| Play / pause, skip forward / back | Plays or pauses the video, or jumps 10 or 30 seconds in either direction. |
| Playback position | Moves to a specific time on the seek bar. |
| Mute / volume | Mutes or unmutes audio and adjusts the volume. |
| Fullscreen / windowed | Switches between in-page and fullscreen viewing. |
| Close | Closes the preview and returns to the list. |
| Edit tags, rename, copy, move, delete, details | Organizes the open file or shows its details directly from the preview. |

**Images and comics**

![Image and comic preview controls for layout, page selection, tap areas, playback, and file actions](docs/images/nook-reader-buttons-en.png)

| Button | Action |
| --- | --- |
| Fit width / fit height | Fits an image or page to the width or height of the preview. |
| Two-page / single-page view | Switches between two-page spreads and single comic pages. |
| Page selection | Jumps to a comic page from a list of thumbnails. |
| Tap area settings | Assigns actions to screen areas, such as turning the page or showing the menu. |
| Fullscreen / normal view, close | Switches display modes or closes the preview. |
| Previous item / Next item | Opens the previous or next file in the list. |
| Continuous playback / Toggle continuous playback | Turns automatic advance on or off and changes the playback order. |
| Edit tags, rename, copy, move, delete, details | Organizes the open image or comic or shows its details. |

## Operations and development

### Configure separate storage for a local demo

Use the [example configuration](nook.config.example.json) to set up `output/demo/nook.config.json` with a local folder, SMB share, or Amazon S3 connection for the demo.

```powershell
& .\scripts\recreate.ps1 -Mode Demo
& .\scripts\start-file-manager.ps1 -Mode Demo
```

Open `http://localhost:18766/` and run **Sync** on first use. The demo stores its catalog and search data in the dedicated `nook-demo` WSL distribution. Before switching, let active jobs finish, stop the launcher with Ctrl+C, and stop the corresponding distribution with `wsl.exe --terminate nook-demo` or `wsl.exe --terminate nook`. Omit `-Mode Demo` to start the regular instance.

### Storage and source layout

| Item | Location |
| --- | --- |
| Original media | Local folders, SMB shares, or Amazon S3 buckets configured in `nook.config.json` |
| WSL environment | `.wsl\nook\ext4.vhdx` |
| Ubuntu image | `.bootstrap\ubuntu-24.04.5-wsl-amd64.wsl`, used when registering the dedicated WSL distribution |
| Runtime data | `/home/nook/runtime/` in WSL contains the Python environment, models, caches, logs, temporary files, and application state |
| File ledger | `/home/nook/runtime/file_ledger.sqlite3` backs the list and file operations. Update it manually with `scripts/update-ledger.py` |
| File manager search | `/home/nook/runtime/explorer_rag_gemma2_256.sqlite3` and `/home/nook/runtime/explorer_rag_gemma2_256.lancedb/` |
| Tag definitions and assignments | `/home/nook/runtime/ui_stars.json` |
| Shared search results and similarity groups | `/home/nook/runtime/search-result-shares/` and `/home/nook/runtime/similar-group-shares/` |
| Event trimmer settings and uploaded references | `/home/nook/runtime/event-trimmer.json` and `/home/nook/runtime/event-trimmer-references/` |
| Standalone RAG CLI data | `/home/nook/runtime/qdrant-server/storage/` |
| Source code | [File manager](src/file_manager/), [preview](src/viewer/), [multimodal search](src/file_manager/content_search/), [standalone RAG CLI](src/rag/), [setup and operations scripts](scripts/) |

The file manager lists the files in its ledger. Use **Sync** to pick up file changes made outside Nook. Moving or deleting files in the file manager updates both the files at their storage location and the ledger.

### Multimodal search and technology stack

The file manager uses EmbeddingGemma 2 for content and similarity search across plain text, images, videos, music and other audio, PDFs, EPUBs, and supported archives such as comic books. Music and audio search uses the recorded sound. Search with a description such as “solo acoustic guitar,” or use an existing track to find similar content. Supported audio extensions are `.wav`, `.mp3`, `.flac`, `.m4a`, `.aac`, `.ogg`, `.opus`, and `.wma`. Use **Sync** after upgrading to index eligible files.

| Layer | Technology |
| --- | --- |
| Server and interface | Python 3.12 HTTP server on Ubuntu 24.04.5 in WSL 2, with an HTML, CSS, and JavaScript interface |
| Media processing | FFmpeg decodes audio into 30-second mono segments at 16 kHz. PySceneDetect identifies video scenes, and FFmpeg extracts one frame from the middle of each scene. |
| Embeddings | EmbeddingGemma 2 via Sentence Transformers and Transformers, with PyTorch 2.11 on CUDA 12.8. The model runs in BF16, and the vectors are truncated to 256 dimensions and normalized. |
| Search index | LanceDB (`explorer_multimodal`) stores vectors in float32 to preserve BF16 values. SQLite tracks which files have been indexed. |
| Standalone RAG CLI | Jina models and Qdrant (`rag_multimodal`) |

[requirements-file-manager-rag.txt](requirements-file-manager-rag.txt) pins search dependencies, and [model-cache.json](model-cache.json) pins the model revision. After setup, the model loads from the local cache.

Indexing runs in a separate process. The runtime directory contains progress in `explorer_rag_index.json` and logs in `logs/explorer-rag-index.log`. If indexing stops, run **Sync** again to process the remaining files.

### Command-line checks

Run these commands from the repository root inside the dedicated WSL distribution.

```sh
# Index the bundled text, images, and videos for standalone RAG search
/home/nook/runtime/.venv/bin/python src/rag/index.py data/rag-test-data

# Smoke test the model, CUDA, and Qdrant
/home/nook/runtime/.venv/bin/python scripts/smoke-test.py

# Run the repository tests
/home/nook/runtime/.venv/bin/python -B -m unittest discover -s tests -v
```

The bundled data is indexed incrementally in the standalone Qdrant collection `rag_multimodal` in each PC's WSL environment.

`src/rag/index.py --rebuild` clears the entire standalone RAG collection and its registration history, then rebuilds it from the specified folders. If you pass only the bundled test folder, the rebuilt collection contains only the bundled data.

To have Codex CLI set up the environment, run this in PowerShell from the repository root.

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Get-Content .\README.md -Raw -Encoding UTF8 | codex exec -C . "Check the prerequisites and set up the environment using the README. Run the smoke test and index the bundled test data. Report any missing prerequisites."
```

## License and references

Project code and documentation are available under the [MIT License](LICENSE). Third-party models, libraries, and assets have their own terms. The file manager uses EmbeddingGemma 2 under Apache 2.0. The standalone CLI uses Jina CLIP v2 under CC BY-NC 4.0 for noncommercial use. The interface uses Material Symbols. [EmbeddingGemma 2 model card](https://huggingface.co/google/embeddinggemma-2) · [Jina CLIP v2 model card](https://huggingface.co/jinaai/jina-clip-v2) · [Material Symbols](https://github.com/google/material-design-icons)

- [Microsoft WSL basic commands](https://learn.microsoft.com/en-us/windows/wsl/basic-commands)
- [NVIDIA CUDA on WSL guide](https://docs.nvidia.com/cuda/wsl-user-guide/)
- [CUDA 12.8 driver requirements](https://docs.nvidia.com/cuda/archive/12.8.0/cuda-toolkit-release-notes/)
- [Ubuntu 24.04 WSL images](https://releases.ubuntu.com/noble/)
