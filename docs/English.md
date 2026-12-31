# TUSGPT-Decide for desktop

[Built with Bilge](https://bilge.gov.tr/license) · [Türkçe](../README.md) · [Downloads](https://github.com/turkerbdonmez/TUSGPT-Decide/releases/tag/v1.2.3) · [SHA-256 checksums](SHA256SUMS)

<p align="center">
  <a href="https://huggingface.co/turkerberkdonmez/TUSGPT-Decide-Reranker#english"><img src="links/reranker.svg" width="32%" alt="Reranker · Hugging Face"></a>
  <a href="https://huggingface.co/turkerberkdonmez/TUSGPT-Decide-GGUF#english"><img src="links/gguf.svg" width="32%" alt="Direct GGUF · Hugging Face"></a>
  <a href="https://huggingface.co/spaces/TUSGPT-Labs/TUSGPT-Decide"><img src="links/labs-en.svg" width="32%" alt="Compare models on TUSGPT Labs"></a>
</p>

**Online demos** · [Reranker](https://huggingface.co/spaces/turkerberkdonmez/TUSGPT-Decide-Reranker-Demo) · [Direct GGUF](https://huggingface.co/spaces/turkerberkdonmez/TUSGPT-Decide-GGUF-Demo)<br>
Hugging Face processes demo inputs online. Use fictional cases only.

TUSGPT-Decide ranks ICD-10 entries for a case written in **Turkish**. You can use the app in English or Turkish. The language setting changes the controls and messages. The original case text, examples and Turkish ICD titles stay in Turkish.

**For research with fictional cases only.** Do not enter personal health information. The order of results does not indicate disease probability. The app has not been validated for clinical use.

![English interface displaying three ranked Turkish ICD entries for a fictional case](English.png)

## Install one desktop package

Download the archive that matches your computer. Compare the file's SHA-256 digest with the [release checksums](SHA256SUMS) before opening it. Each package includes the runtime. You can download a model from within the app.

| Platform | Archive | First launch |
|---|---|---|
| Mac | [Universal ZIP](https://github.com/turkerbdonmez/TUSGPT-Decide/releases/download/v1.2.3/TUSGPT-Decide-macOS-Universal.zip) | Extract and move the app to Applications. It selects the native architecture. |
| Apple Silicon, macOS 12.3+ | [arm64 ZIP](https://github.com/turkerbdonmez/TUSGPT-Decide/releases/download/v1.2.3/TUSGPT-Decide-macOS-arm64.zip) | A smaller download for Apple Silicon. |
| Intel Mac, macOS 12.0+ | [x86_64 ZIP](https://github.com/turkerbdonmez/TUSGPT-Decide/releases/download/v1.2.3/TUSGPT-Decide-macOS-x86_64.zip) | A smaller download for Intel hardware. |
| Windows 10 1809+ or Windows 11 x64 | [Windows ZIP](https://github.com/turkerbdonmez/TUSGPT-Decide/releases/download/v1.2.3/TUSGPT-Decide-Windows-x64.zip) | Extract the entire folder and open TUSGPT-Decide.exe. |
| Linux x86_64 | [Linux tar.gz](https://github.com/turkerbdonmez/TUSGPT-Decide/releases/download/v1.2.3/TUSGPT-Decide-Linux-x86_64.tar.gz) | Preserve file permissions and links. Run ./TUSGPT-Decide from the extracted folder. |

The Mac packages use ad hoc signing without Apple notarization. The Windows launcher is unsigned. These platform targets reflect the packaged dependencies. Tests ran on an Apple Silicon Mac, with Rosetta for the Intel build. The [Windows Server 2022 and Ubuntu 24.04 checks](https://github.com/turkerbdonmez/TUSGPT-Decide/actions/workflows/portable.yml) exercise the packaged Qt interfaces, including the dropdowns and result count controls, in offscreen mode. Physical Intel Macs, older macOS versions, desktop Windows versions, and model inference on Windows or Linux still need testing. Direct requires macOS 13.3 or newer, and MLX requires macOS 14 or newer on Apple Silicon. On Linux, Reranker targets glibc 2.28 or newer. Direct requires glibc 2.34 or newer, GLIBCXX_3.4.30 and OpenSSL 3.

If the Qt runtime reports a missing graphics library on Ubuntu 24.04, install the system dependencies used in the package test.

```sh
sudo apt-get install libegl1 libgl1 libxkbcommon-x11-0 libx11-xcb1 libxcb-cursor0 libgomp1
```

Alternatively, download the archives from [GitHub Packages](https://github.com/users/turkerbdonmez/packages/container/package/tusgpt-decide). Each [platform command](../README.md#github-packages-ile-indirme) uses [ORAS](https://oras.land/docs/installation/) to retrieve one application archive and its checksum file. Private package downloads require a GitHub account with package access. Sign in with `oras login ghcr.io` using a classic personal access token with the `read:packages` scope at the password prompt. For browser downloads, use [Releases](https://github.com/turkerbdonmez/TUSGPT-Decide/releases/tag/v1.2.3).

## Choose a model

1. Select **English** in the bottom row of the welcome screen. To switch later, open **Ayarlar → Dil / Language**, select **English** and click **Uygula**. The app remembers the selection.
2. Choose **BF16** for full precision or **Q4_K_M** for the smallest Reranker download. Select **Location** if you need a different storage drive.
3. Click **Download model**. The app downloads the file from Hugging Face, verifies its size and SHA-256 digest and loads it. If the app recognizes an existing model, click **Open model**. You can also use **Search locally** or **Choose file**.
4. While the [Reranker](https://huggingface.co/turkerberkdonmez/TUSGPT-Decide-Reranker) and [Direct](https://huggingface.co/turkerberkdonmez/TUSGPT-Decide-GGUF) repositories are private, in-app downloads require a local Hugging Face login with read access. Use the Hugging Face CLI command `hf auth login` on this computer. A web browser login alone does not authorize the app. Never paste a token into the model URL or case field.

![Welcome screen with the English language option](First-launch.png)

## Try a case

When **Ready** appears, click **Try example**. Use **Next example** to cycle through 20 fictional Turkish cases in random order without repeats within a round. Editing the draft hides this button. Press **Enter** to submit or **Shift + Enter** for a new line.

The examples were deliberately selected because the expected code ranked first in all eight editions during screening. They illustrate how the app works. They cannot be used to estimate accuracy.

- **Settings** lets you display one to ten results, toggle ICD codes and view timing, token count and peak process memory.
- **All codes** adds a local search across 15,799 entries. Badges identify additional matches. Turn it off to return to the original ranking.
- **Settings → Experimental** opens the Direct GGUF selector. Reranker supports 2,048 tokens and Direct supports 8,192, including special tokens. The app warns if a case exceeds the limit.
- **Manage models** lets you switch local files or resume interrupted downloads. Choose the same edition and folder to resume.

![Settings for language and output options](Settings.png)

After loading a model, ranking runs locally. Case history lives in the current window. Preferences, model locations and numeric example positions are saved on the computer. **Copy** sends the visible results to your operating system's clipboard.

[Model details](Modeller.json) · [Verification notes in Turkish](Dogrulama.md) · [License and attribution](Adlandirma-ve-lisans.md)
