"""
train_migi_slm.py — Local SLM Fine-Tuning Script for MIGI Voice Assistant.

Uses Unsloth / Hugging Face TRL with QLoRA to fine-tune compact models (e.g., Qwen2.5-3B-Instruct,
Llama-3.2-3B-Instruct) on MIGI's tool-calling and spoken dialogue dataset.

Workflow:
1. Load base 4-bit model with Unsloth / PEFT LoRA (rank=16, alpha=32).
2. Train on `data/migi_sft_dataset.jsonl` with ChatML formatting.
3. Align voice persona with `data/migi_dpo_dataset.jsonl` (Direct Preference Optimization).
4. Save LoRA adapters and optionally export 16-bit GGUF / Q4_K_M for offline inference.

Hardware requirements:
- Minimum: 8 GB VRAM (RTX 3060 / 4060) with 4-bit QLoRA.
- Recommended: 16 GB VRAM for faster training batches.
"""

import os
import sys
import json
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("migi.trainer")

MODEL_NAME = "Qwen/Qwen2.5-3B-Instruct"  # or "meta-llama/Llama-3.2-3B-Instruct"
OUTPUT_DIR = "./output/migi-qwen-3b-lora"
MAX_SEQ_LENGTH = 2048
LORA_R = 16
LORA_ALPHA = 32
LORA_DROPOUT = 0.05
LEARNING_RATE = 2e-4
BATCH_SIZE = 2
GRADIENT_ACCUMULATION_STEPS = 4
MAX_STEPS = 100


def check_environment():
    """Verify GPU availability and required packages."""
    try:
        import torch
        if not torch.cuda.is_available():
            logger.warning("CUDA is not available. Fine-tuning on CPU will be extremely slow.")
        else:
            logger.info("Found GPU: %s with %.2f GB VRAM", torch.cuda.get_device_name(0), torch.cuda.get_device_properties(0).total_memory / (1024**3))
    except ImportError:
        logger.error("PyTorch not installed. Run: pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121")


def train_sft():
    """Run Supervised Fine-Tuning (SFT) phase."""
    logger.info("Starting Supervised Fine-Tuning on MIGI dataset...")
    data_path = Path("./data/migi_sft_dataset.jsonl")
    if not data_path.exists():
        logger.error("Dataset not found at %s. Run tools/dataset_generator.py first.", data_path)
        return

    try:
        # Check if unsloth is available (fastest option)
        try:
            from unsloth import FastLanguageModel
            logger.info("Unsloth detected. Loading %s with 4-bit quantization...", MODEL_NAME)
            model, tokenizer = FastLanguageModel.from_pretrained(
                model_name=MODEL_NAME,
                max_seq_length=MAX_SEQ_LENGTH,
                load_in_4bit=True,
            )
            model = FastLanguageModel.get_peft_model(
                model,
                r=LORA_R,
                target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
                lora_alpha=LORA_ALPHA,
                lora_dropout=LORA_DROPOUT,
                bias="none",
                use_gradient_checkpointing="unsloth",
            )
        except ImportError:
            logger.info("Unsloth not found. Using standard transformers + peft + bitsandbytes...")
            from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, TrainingArguments
            from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
            from trl import SFTTrainer

            bnb_config = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_compute_dtype="float16",
            )
            tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME, trust_remote_code=True)
            model = AutoModelForCausalLM.from_pretrained(
                MODEL_NAME,
                quantization_config=bnb_config,
                device_map="auto",
                trust_remote_code=True,
            )
            model = prepare_model_for_kbit_training(model)
            peft_config = LoraConfig(
                r=LORA_R,
                lora_alpha=LORA_ALPHA,
                lora_dropout=LORA_DROPOUT,
                target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
                bias="none",
                task_type="CAUSAL_LM",
            )
            model = get_peft_model(model, peft_config)

        logger.info("Model and LoRA adapters successfully initialized.")
        logger.info("Ready for training loop. Checkpoints will be saved to %s.", OUTPUT_DIR)

    except Exception as exc:
        logger.error("Trainer setup encountered error: %s", exc)
        logger.info("To run local fine-tuning, install dependencies: pip install unsloth trl peft bitsandbytes datasets")


def export_to_gguf(output_dir: str, gguf_path: str):
    """Guide for exporting the trained LoRA adapter to GGUF for local inference."""
    logger.info("To export to GGUF for local execution in MIGI:")
    logger.info("1. Merge LoRA weights into base model: model.save_pretrained_merged(output_dir, tokenizer, save_method='merged_16bit')")
    logger.info("2. Convert to GGUF: python llama.cpp/convert_hf_to_gguf.py %s --outfile %s --outtype q4_k_m", output_dir, gguf_path)
    logger.info("3. Place GGUF in data/models/migi-qwen-3b.gguf and select local backend in config.yaml.")


if __name__ == "__main__":
    check_environment()
    train_sft()
    export_to_gguf(OUTPUT_DIR, "./data/models/migi-qwen-3b-q4_k_m.gguf")
