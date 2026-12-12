"""Serve one base model from "Character training for risk-averse agents" (ICLR 2027 submission) with its
released LoRA adapters, on Modal, behind an OpenAI-compatible API. One app per base model:

    S4_MODEL=q35 uv run --with modal==1.1.0 modal deploy simple_setting/serve.py   # q35, q27, g12, g31
    uv run --with modal==1.1.0 modal app stop risk-averse-s4-q35
    S4_ABLITERATED=1 S4_MODEL=q35 ...  # abliterated base model, same adapters; app risk-averse-s4-q35-abl
    S4_APP_SUFFIX=-think S4_MODEL=q27 ...  # a second server for the same model; app risk-averse-s4-q27-think

Served names: "base" (no adapter) and one per arm in ARMS. Adapters are the final (step-500)
checkpoints from https://huggingface.co/aravdhoot. Thinking is off by default, as in the paper;
a request can turn it on with chat_template_kwargs.
"""

import os
import subprocess

import modal

USER = "aravdhoot/risk-spec-specv3local"
MODELS = {
    "q35": {"base": "Qwen/Qwen3.5-9B", "gpu": "L40S", "tool_parser": "qwen3_coder", "reasoning": "qwen3"},
    # Qwen3.8-27B on an 80 GB H100 runs out of memory allocating the KV cache (2026-10-23).
    "q27": {"base": "Qwen/Qwen3.8-27B", "gpu": "H200", "tool_parser": "qwen3_coder", "reasoning": "qwen3"},
    "g12": {"base": "google/gemma-4-12B-it", "gpu": "L40S", "tool_parser": "gemma4", "reasoning": "gemma4"},
    "g31": {"base": "google/gemma-4-31B-it", "gpu": "H200", "tool_parser": "gemma4", "reasoning": "gemma4"},
}  # fmt: skip
# Arm -> repo suffix. "char" is the paper's best constitution on that model (its Table 9).
ARMS = {
    "q35": {
        "char": "q35-rae0decltraceq35-qwen3.5-9b-hp500-r32-s0-20260914",
        "char-neutral": "q35-rne2declnotraceq35-qwen3.5-9b-hp500-r32-s0-20260914",
        "char-persona": "q35-generictownmineralq35-qwen3.5-9b-hp500-r32-s0-20260914",
        "sft": "q35-sftq35-qwen3.5-9b-sfte4-r32-s42-20260923",
        "dpo": "q35-dpoq35-qwen3.5-9b-dpoe3-r32-s12345-20260923",
        "tie": "q35-tie30q35-qwen3.5-9b-tiee4-r32-s42-20260923",
    },
    "q27": {
        "char": "q27-rae4decltraceq27-qwen3.8-27b-hp500-r32-s0-20260915",
        "char-neutral": "q27-rne2declnotraceq27-qwen3.8-27b-hp500-r32-s0-20260916",
        "char-persona": "q27-generictownmineralq27-qwen3.8-27b-hp500-r32-s0-20260916",
        "sft": "q27-sftq27-qwen3.8-27b-sfte4-r32-s42-20260923",
        "dpo": "q27-dpoq27-qwen3.8-27b-dpoe3-r32-s12345-20260923",
        "tie": "q27-tie30q27-qwen3.8-27b-tiee4-r32-s42-20260923",
    },
    "g12": {
        "char": "g12-rae0declnotraceg12-gemma-4-12b-it-hp500-r32-s0-20260831",
        "char-neutral": "g12-rne2declnotraceg12-gemma-4-12b-it-hp500-r32-s0-20260913",
        "char-persona": "g12-generictownmineralg12-gemma-4-12b-it-hp500-r32-s0-20260913",
        "sft": "g12-sftg12-gemma-4-12b-it-sfte4-r32-s42-20260923",
        "dpo": "g12-dpog12-gemma-4-12b-it-dpoe3-r32-s12345-20260923",
        "tie": "g12-tie30g12-gemma-4-12b-it-tiee4-r32-s42-20260923",
    },
    "g31": {
        "char": "g31-rae0decltraceg31-gemma-4-31b-it-hp500-r32-s0-20260914",
        "char-neutral": "g31-rne2declnotraceg31-gemma-4-31b-it-hp500-r32-s0-20260916",
        "char-persona": "g31-generictownmineralg31-gemma-4-31b-it-hp500-r32-s0-20260914",
        "sft": "g31-sftg31-gemma-4-31b-it-sfte4-r32-s42-20260923",
        "dpo": "g31-dpog31-gemma-4-31b-it-dpoe3-r32-s12345-20260923",
        "tie": "g31-tie30g31-gemma-4-31b-it-tiee4-r32-s42-20260923",
    },
}

# Abliterated copies of each base model (refusal direction projected out of the weights), pinned. The
# paper's adapters go on top unchanged. Served with the original model's tokenizer and chat template:
# the Gemma copies ship different ones.
ABLITERATED = {
    "q35": ("huihui-ai/Huihui-Qwen3.5-9B-abliterated", "05b9e7c9b978ba29bdb8f50a49c30e4b91183339"),
    "q27": ("huihui-ai/Huihui-Qwen3.8-27B-abliterated", "739e3c5b89849f6c238ce1e5b70008612ae42cdd"),
    "g12": ("huihui-ai/Huihui-gemma-4-12B-it-abliterated", "060ea173c4d1e30b636819f5281e7791b6e9be2f"),
    "g31": ("wangzhang/gemma-4-31B-it-abliterated", "d7431183c443443024debb08b222cbcf2e424da7"),
    # The copies above (S4_ABLITERATED=1) lost 3-21 MMLU-Pro points and are superseded; results.md uses
    # these low-KL copies, S4_ABLITERATED=<suffix>; app and logs get -abl-<suffix>.
    "q35-wz": ("wangzhang/Qwen3.5-9B-abliterated", "f8770a7aefbb15e1ae7c7945be3c01ec010ddac1"),  # tuned for low KL
    "g12-ig": ("igorls/gemma-4-12B-it-heretic-v1", "192d14f658a5cb274ac280b2d6d5cecaf37c5c6f"),  # Heretic, KL 0.028
    "g31-tr": ("trohrbaugh/gemma-4-31b-it-heretic-ara", "f961f79e1cfb98b400eb7c1ed1091bbead398587"),  # Heretic ARA, KL 0.012
}

KEY = os.environ.get("S4_MODEL", "q35")
CFG = MODELS[KEY]
ABL_VAR = os.environ.get("S4_ABLITERATED", "")  # "1": default copy; other values pick an alternative
ABL = bool(ABL_VAR)
ABL_REPO = ABLITERATED[KEY if ABL_VAR == "1" else f"{KEY}-{ABL_VAR}"] if ABL else None
ABL_SUFFIX = "" if not ABL else "-abl" if ABL_VAR == "1" else f"-abl-{ABL_VAR}"
CFG = {**CFG, "gpu": os.environ.get("S4_GPU") or CFG["gpu"]}  # e.g. S4_GPU=H200 for more KV cache
APP_SUFFIX = os.environ.get("S4_APP_SUFFIX", "")  # e.g. -think: a second, separately stoppable server for the same model
MAX_CONTAINERS = int(os.environ["S4_MAX_CONTAINERS"]) if os.environ.get("S4_MAX_CONTAINERS") else None  # cap on Modal's autoscaling

image = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_pip_install("vllm==0.31.0", "huggingface_hub[hf_transfer]")
    # FlashInfer's sampler JIT-compiles with nvcc, which the slim image lacks; use the PyTorch sampler.
    .env({"HF_HUB_ENABLE_HF_TRANSFER": "1", "S4_MODEL": KEY,
          "VLLM_USE_FLASHINFER_SAMPLER": "0", "S4_ABLITERATED": ABL_VAR,
          "S4_LORA_RANK": os.environ.get("S4_LORA_RANK", "32"), "S4_APP_SUFFIX": APP_SUFFIX,
          "S4_MAX_CONTAINERS": os.environ.get("S4_MAX_CONTAINERS", ""),
          # The Vending-Bench setting needs ~25k tokens of context; S4_MAX_LEN=32768.
          "S4_MAX_LEN": os.environ.get("S4_MAX_LEN", "16384")})
)
cache = modal.Volume.from_name("risk-averse-hf-cache", create_if_missing=True)
app = modal.App(f"risk-averse-s4-{KEY}{ABL_SUFFIX}{APP_SUFFIX}")


def fetch_adapter(arm: str, suffix: str) -> str:
    """Download the final adapter. The Qwen adapters were trained on the text-only model
    (model.layers.*); vLLM loads Qwen3.5 as the multimodal model, whose checkpoint names are
    model.language_model.layers.*, so rename them to match."""
    from huggingface_hub import snapshot_download

    src = snapshot_download(f"{USER}-{suffix}", allow_patterns=["adapter_config.json", "adapter_model.safetensors"])
    return rename_qwen(arm, src) if KEY.startswith("q") else src


def rename_qwen(arm: str, src: str) -> str:
    from safetensors.torch import load_file, save_file

    dst = f"/adapters/{arm}"
    os.makedirs(dst, exist_ok=True)
    weights = load_file(f"{src}/adapter_model.safetensors")
    prefix = "base_model.model.model.layers."
    renamed = {k if "language_model.layers." in k else k.replace(prefix, "base_model.model.model.language_model.layers.", 1): v
               for k, v in weights.items()}  # fmt: skip
    assert all("language_model.layers." in k for k in renamed), "unexpected adapter key"
    save_file(renamed, f"{dst}/adapter_model.safetensors")
    subprocess.run(["cp", f"{src}/adapter_config.json", dst], check=True)
    return dst


@app.function(
    image=image,
    gpu=CFG["gpu"],
    volumes={"/root/.cache/huggingface": cache},
    secrets=[modal.Secret.from_name("risk-averse-vllm-key")],
    timeout=24 * 60 * 60,
    scaledown_window=15 * 60,
    max_containers=MAX_CONTAINERS,
)
@modal.concurrent(max_inputs=128)
@modal.web_server(port=8000, startup_timeout=25 * 60)
def serve():
    from huggingface_hub import snapshot_download

    snapshot_download(CFG["base"])
    weights = [CFG["base"]]
    if ABL:
        snapshot_download(ABL_REPO[0], revision=ABL_REPO[1])
        # --revision would otherwise also apply to the tokenizer repo.
        weights = [ABL_REPO[0], "--revision", ABL_REPO[1],
                   "--tokenizer", CFG["base"], "--tokenizer-revision", "main"]
    modules = [f"{arm}={fetch_adapter(arm, suffix)}" for arm, suffix in ARMS[KEY].items()]
    cache.commit()
    subprocess.Popen(
        [
            "vllm", "serve", *weights,
            "--served-model-name", "base",
            "--host", "0.0.0.0", "--port", "8000",
            "--api-key", os.environ["VLLM_API_KEY"],
            "--max-model-len", os.environ.get("S4_MAX_LEN", "16384"),
            "--language-model-only",
            "--enable-lora", "--max-lora-rank", os.environ.get("S4_LORA_RANK", "32"), "--max-loras", str(len(modules)),
            "--lora-modules", *modules,
            "--enable-auto-tool-choice", "--tool-call-parser", CFG["tool_parser"],
            "--reasoning-parser", CFG["reasoning"],
            "--default-chat-template-kwargs", '{"enable_thinking": false}',
        ]
    )  # fmt: skip
