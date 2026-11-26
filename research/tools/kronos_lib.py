r"""Kronos (the open-source K-line foundation model, MIT, github.com/shiyu-coder/Kronos) for research: sampled future paths.

It runs only in its own venv (data/kronos/venv, CPU PyTorch); the agent's .venv never imports torch. The Kronos code is
cloned to data/kronos/Kronos and the weights are cached in data/kronos/hf (both under data/, outside git).

KronosPredictor averages its samples into one path. sample_paths() keeps every path, because the cone and the
up-probability need them; the loop is auto_regressive_inference() of model/kronos.py without the averaging.
Crypto as in the paper (arXiv 2508.02739, appendix B): OHLC only, volume and amount zero. Its pre-training data ends in
June 2024, so tests use July 2024 onwards only.
"""
from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
KDIR = ROOT / "data" / "kronos"
os.environ.setdefault("HF_HOME", str(KDIR / "hf"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
sys.path.insert(0, str(KDIR / "Kronos"))

import torch  # noqa: E402
import torch.nn.functional as F  # noqa: E402
from model.kronos import Kronos, KronosTokenizer, sample_from_logits  # noqa: E402

# name -> (model, tokenizer, max context)
MODELS = {"mini": ("NeoQuasar/Kronos-mini", "NeoQuasar/Kronos-Tokenizer-2k", 2048),
          "small": ("NeoQuasar/Kronos-small", "NeoQuasar/Kronos-Tokenizer-base", 512),
          "base": ("NeoQuasar/Kronos-base", "NeoQuasar/Kronos-Tokenizer-base", 512)}


def idle_priority() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)


def load(name: str = "small"):
    """(tokenizer, model, max context) in eval mode on the CPU."""
    m, t, ctx = MODELS[name]
    return KronosTokenizer.from_pretrained(t).eval(), Kronos.from_pretrained(m).eval(), ctx


def stamps(times_ms) -> np.ndarray:
    """Kronos' time features (minute, hour, weekday Monday=0, day of month, month) of candle open times in ms, UTC."""
    t = np.asarray(times_ms, dtype=np.int64).astype("datetime64[ms]")
    days = t.astype("datetime64[D]")
    months = t.astype("datetime64[M]")
    return np.stack([t.astype("datetime64[m]").astype(np.int64) % 60,
                     t.astype("datetime64[h]").astype(np.int64) % 24,
                     (days.astype(np.int64) + 3) % 7,
                     (days - months.astype("datetime64[D]")).astype(np.int64) + 1,
                     months.astype(np.int64) % 12 + 1], axis=1).astype(np.float32)


def sample_paths(tok, mod, ohlc: np.ndarray, t_x: np.ndarray, t_y: np.ndarray, samples: int = 20, T: float = 1.0,
                 top_p: float = 0.9, ctx: int = 512, clip: float = 5.0, seed: int | None = None) -> np.ndarray:
    """Sampled future OHLC paths.

    ohlc: (B, n, 4) windows of the same length n <= ctx; t_x: (B, n) and t_y: (B, h) candle open times in ms.
    Returns (B, samples, h, 4) prices.
    """
    if seed is not None:
        torch.manual_seed(seed)
    B, n, _ = ohlc.shape
    h = t_y.shape[1]
    x = np.zeros((B, n, 6), np.float32)
    x[:, :, :4] = ohlc
    mean, std = x.mean(axis=1, keepdims=True), x.std(axis=1, keepdims=True)
    xn = np.clip((x - mean) / (std + 1e-5), -clip, clip)
    sx = np.stack([stamps(r) for r in t_x])
    sy = np.stack([stamps(r) for r in t_y])
    with torch.no_grad():
        X = torch.from_numpy(xn).repeat_interleave(samples, 0)
        full_stamp = torch.from_numpy(np.concatenate([sx, sy], axis=1)).repeat_interleave(samples, 0)
        pre, post = tok.encode(X, half=True)
        for i in range(h):
            end = n + i
            start = max(0, end - ctx)
            s1_logits, context = mod.decode_s1(pre[:, start:end], post[:, start:end], full_stamp[:, start:end])
            s1 = sample_from_logits(s1_logits[:, -1, :], temperature=T, top_k=0, top_p=top_p, sample_logits=True)
            s2_logits = mod.decode_s2(context, s1)
            s2 = sample_from_logits(s2_logits[:, -1, :], temperature=T, top_k=0, top_p=top_p, sample_logits=True)
            pre, post = torch.cat([pre, s1], dim=1), torch.cat([post, s2], dim=1)
        start = max(0, n + h - ctx)
        z = tok.decode([pre[:, start:].contiguous(), post[:, start:].contiguous()], half=True)
        z = z[:, -h:, :].numpy().reshape(B, samples, h, 6)
    prices = z * (std[:, None] + 1e-5) + mean[:, None]
    return prices[..., :4]


def _rope(rotary, pos: int, n: int):
    """cos/sin of Kronos' rotary embedding for absolute positions pos..pos+n-1 (its own cache only starts at 0)."""
    t = torch.arange(pos, pos + n, dtype=rotary.inv_freq.dtype)
    emb = torch.cat([torch.outer(t, rotary.inv_freq)] * 2, dim=-1)
    return emb.cos()[None, None], emb.sin()[None, None]


def _rotate_half(x):
    x1, x2 = x.chunk(2, dim=-1)
    return torch.cat((-x2, x1), dim=-1)


def _blocks_cached(blocks, x, cache: list, pos: int):
    """Kronos TransformerBlocks (causal self-attention, rotary positions from 0) on new tokens at positions pos..,
    reusing and extending each block's (k, v) cache. The same arithmetic as TransformerBlock.forward in eval mode."""
    B, n, _ = x.shape
    for i, block in enumerate(blocks):
        att = block.self_attn
        hcur = block.norm1(x)
        q, k, v = (proj(hcur).view(B, n, att.n_heads, att.head_dim).transpose(1, 2)
                   for proj in (att.q_proj, att.k_proj, att.v_proj))
        cos, sin = _rope(att.rotary, pos, n)
        q, k = q * cos + _rotate_half(q) * sin, k * cos + _rotate_half(k) * sin
        if cache[i] is not None:
            k, v = torch.cat([cache[i][0], k], dim=2), torch.cat([cache[i][1], v], dim=2)
        cache[i] = (k, v)
        total = k.size(2)
        if n == 1:
            out = F.scaled_dot_product_attention(q, k, v)
        elif total == n:
            out = F.scaled_dot_product_attention(q, k, v, is_causal=True)
        else:  # several new tokens after a cache: each sees the cache and the new tokens up to itself
            mask = torch.ones(n, total, dtype=torch.bool).tril(diagonal=total - n)
            out = F.scaled_dot_product_attention(q, k, v, attn_mask=mask)
        x = x + att.out_proj(out.transpose(1, 2).contiguous().view(B, n, att.d_model))
        x = x + block.ffn(block.norm2(x))
    return x


def _cross_kv(mod, hid):
    """Keys and values of the dependency layer's cross-attention over hidden states. At inference its query is one
    token, so Kronos' rotary embedding there is the identity (position 0) and the keys can be cached."""
    ca = mod.dep_layer.cross_attn
    B, n, _ = hid.shape
    return (ca.k_proj(hid).view(B, n, ca.n_heads, ca.head_dim).transpose(1, 2),
            ca.v_proj(hid).view(B, n, ca.n_heads, ca.head_dim).transpose(1, 2))


def _s2_logits(mod, ck, cv, hid_last, s1):
    """Kronos.decode_s2(context, s1)[:, -1] from the cached cross-attention keys/values and the last hidden state."""
    ca = mod.dep_layer.cross_attn
    B = s1.size(0)
    q = ca.q_proj(mod.embedding.emb_s1(s1)).view(B, 1, ca.n_heads, ca.head_dim).transpose(1, 2)
    out = F.scaled_dot_product_attention(q, ck, cv)
    attn = ca.out_proj(out.transpose(1, 2).contiguous().view(B, 1, ca.d_model))
    return mod.head.cond_forward(mod.dep_layer.norm(hid_last[:, None, :] + attn))[:, -1, :]


def sample_paths_cached(tok, mod, ohlc: np.ndarray, t_x: np.ndarray, t_y: np.ndarray, samples: int = 20,
                        T: float = 1.0, top_p: float = 0.9, ctx: int = 512, clip: float = 5.0,
                        seed: int | None = None, keep_logits: bool = False):
    """sample_paths() with key/value caches: the context runs once per window (shared by its paths) through the model
    and the tokenizer's causal decoder, then one token per step. Valid while context + horizon <= the model's max
    context (no sliding window, so the rotary positions never shift). The same result as Kronos' own decoding
    (check_cache()). With keep_logits it also returns the tokens, the time stamps and every step's logits.
    """
    B, n, _ = ohlc.shape
    h = t_y.shape[1]
    if n + h > ctx:
        raise ValueError(f"context {n} + horizon {h} > max context {ctx}")
    x = np.zeros((B, n, 6), np.float32)
    x[:, :, :4] = ohlc
    mean, std = x.mean(axis=1, keepdims=True), x.std(axis=1, keepdims=True)
    xn = np.clip((x - mean) / (std + 1e-5), -clip, clip)
    stamp = torch.from_numpy(np.concatenate([np.stack([stamps(r) for r in t_x]), np.stack([stamps(r) for r in t_y])], 1))
    rep = lambda a: a.repeat_interleave(samples, 0)  # noqa: E731
    logits = []
    with torch.no_grad():
        pre0, post0 = tok.encode(torch.from_numpy(xn), half=True)
        cache: list = [None] * len(mod.transformer)
        hid = mod.norm(_blocks_cached(mod.transformer, mod.embedding([pre0, post0]) + mod.time_emb(stamp[:, :n]), cache, 0))
        ck, cv = _cross_kv(mod, hid)
        cache = [(rep(k), rep(v)) for k, v in cache]
        ck, cv, last, stamp = rep(ck), rep(cv), rep(hid[:, -1, :]), rep(stamp)
        if seed is not None:
            torch.manual_seed(seed)
        new_pre, new_post = [], []
        for i in range(h):
            s1_logits = mod.head(last)
            s1 = sample_from_logits(s1_logits, temperature=T, top_k=0, top_p=top_p, sample_logits=True)
            s2_logits = _s2_logits(mod, ck, cv, last, s1)
            s2 = sample_from_logits(s2_logits, temperature=T, top_k=0, top_p=top_p, sample_logits=True)
            if keep_logits:
                logits.append((s1_logits, s2_logits))
            new_pre.append(s1)
            new_post.append(s2)
            if i < h - 1:
                step = mod.norm(_blocks_cached(mod.transformer, mod.embedding([s1, s2]) + mod.time_emb(stamp[:, n + i:n + i + 1]),
                                               cache, n + i))
                k1, v1 = _cross_kv(mod, step)
                ck, cv, last = torch.cat([ck, k1], dim=2), torch.cat([cv, v1], dim=2), step[:, -1, :]
        new_pre, new_post = torch.cat(new_pre, dim=1), torch.cat(new_post, dim=1)
        # the tokenizer's decoder is causal too: the shared context once per window, then the sampled tokens
        dcache: list = [None] * len(tok.decoder)
        _blocks_cached(tok.decoder, tok.post_quant_embed(tok.indices_to_bits([pre0, post0], half=True)), dcache, 0)
        dcache = [(rep(k), rep(v)) for k, v in dcache]
        z = tok.head(_blocks_cached(tok.decoder, tok.post_quant_embed(tok.indices_to_bits([new_pre, new_post], half=True)),
                                    dcache, n))
        z = z.numpy().reshape(B, samples, h, 6)
    prices = (z * (std[:, None] + 1e-5) + mean[:, None])[..., :4]
    if keep_logits:
        return prices, torch.cat([rep(pre0), new_pre], 1), torch.cat([rep(post0), new_post], 1), stamp, logits
    return prices


def check_cache(tok, mod, ohlc, t_x, t_y, samples: int = 3, ctx: int = 512) -> tuple[float, float]:
    """The cached sampler against Kronos' own decode_s1/decode_s2 and tokenizer decode on the same tokens: the largest
    logit difference and the largest relative price difference."""
    prices, pre, post, stamp, logits = sample_paths_cached(tok, mod, ohlc, t_x, t_y, samples=samples, ctx=ctx, seed=3,
                                                           keep_logits=True)
    n, h = t_x.shape[1], t_y.shape[1]
    worst = 0.0
    with torch.no_grad():
        for i, (l1, l2) in enumerate(logits):
            ref1, context = mod.decode_s1(pre[:, :n + i], post[:, :n + i], stamp[:, :n + i])
            ref2 = mod.decode_s2(context, pre[:, n + i:n + i + 1])[:, -1, :]
            worst = max(worst, float((ref1[:, -1, :] - l1).abs().max()), float((ref2 - l2).abs().max()))
        z = tok.decode([pre, post], half=True)[:, -h:, :].numpy().reshape(ohlc.shape[0], samples, h, 6)
    x = np.zeros((*ohlc.shape[:2], 6), np.float32)
    x[:, :, :4] = ohlc
    mean, std = x.mean(axis=1, keepdims=True), x.std(axis=1, keepdims=True)
    ref = (z * (std[:, None] + 1e-5) + mean[:, None])[..., :4]
    return worst, float(np.abs(prices / ref - 1).max())


def hourly(t15: np.ndarray, o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, hours: int = 1):
    """Complete hourly (or `hours`-hour) candles from 15m candles: (open times, OHLC (n, 4))."""
    step = 3_600_000 * hours
    g = t15 // step
    starts = np.flatnonzero(np.r_[True, g[1:] != g[:-1]])
    ends = np.r_[starts[1:], len(t15)]
    ohlc = np.stack([o[starts], np.maximum.reduceat(h, starts), np.minimum.reduceat(l, starts), c[ends - 1]], axis=1)
    keep = (ends - starts) == 4 * hours
    return g[starts][keep] * step, ohlc[keep]
