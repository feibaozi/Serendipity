"""Pure-PyTorch Deep Learning Architectures for Quant Studio (Package Q4B).

Models (all lazy-importing ``torch`` so backend startup is never blocked):
1. ``CrossSectionMLP``: Cross-sectional tabular MLP with LayerNorm & residual skip.
2. ``StockSeqGRU``: 2-layer GRU over trailing ``L``-day factor sequences.
3. ``StockSeqTransformer``: Positional-encoded Transformer encoder over trailing ``L``-day sequences.
4. ``IndustryChainGAT``: 2-layer pure-PyTorch Multi-Head Graph Attention Network over
   Serendipity's directed industry-chain stock graph (gracefully falls back to self-loop
   attention when no edges are present; zero PyG/DGL C++ build dependency).

Losses:
- ``ICLoss``: Differentiable negative Pearson IC loss.
- ``CosineRankLoss``: Centered cosine similarity + pairwise ranking margin loss.
"""
from __future__ import annotations

from typing import Any


def _import_torch() -> tuple[Any, Any, Any]:
    try:
        import torch
        import torch.nn as nn
        import torch.nn.functional as F
    except ImportError as exc:
        raise RuntimeError(
            "PyTorch is not installed in the active Python environment. "
            "Install torch or switch to tabular ML (Ridge / LightGBM)."
        ) from exc
    return torch, nn, F


def build_ic_loss() -> Any:
    """Return a differentiable negative Pearson IC loss module."""
    torch, nn, _ = _import_torch()

    class ICLoss(nn.Module):
        def __init__(self, eps: float = 1e-8) -> None:
            super().__init__()
            self.eps = eps

        def forward(self, pred: Any, target: Any) -> Any:
            p = pred.reshape(-1)
            t = target.reshape(-1)
            mask = torch.isfinite(p) & torch.isfinite(t)
            p = p[mask]
            t = t[mask]
            if p.numel() < 3:
                return torch.zeros((), device=pred.device, dtype=pred.dtype, requires_grad=True)
            p_c = p - p.mean()
            t_c = t - t.mean()
            denom = torch.sqrt((p_c * p_c).sum() * (t_c * t_c).sum() + self.eps)
            ic = (p_c * t_c).sum() / denom
            return -ic

    return ICLoss()


def build_cosine_rank_loss() -> Any:
    """Return a centered cosine + smooth rank alignment loss module."""
    torch, nn, F = _import_torch()

    class CosineRankLoss(nn.Module):
        def __init__(self, eps: float = 1e-8) -> None:
            super().__init__()
            self.eps = eps

        def forward(self, pred: Any, target: Any) -> Any:
            p = pred.reshape(-1)
            t = target.reshape(-1)
            mask = torch.isfinite(p) & torch.isfinite(t)
            p = p[mask]
            t = t[mask]
            if p.numel() < 3:
                return torch.zeros((), device=pred.device, dtype=pred.dtype, requires_grad=True)
            p_c = p - p.mean()
            t_c = t - t.mean()
            cos = F.cosine_similarity(p_c.unsqueeze(0), t_c.unsqueeze(0), dim=1, eps=self.eps).mean()
            # Normalize target to zero-mean unit-std for auxiliary MSE stability
            t_std = t_c.std() + self.eps
            p_std = p_c.std() + self.eps
            mse_rank = F.mse_loss(p_c / p_std, t_c / t_std)
            return (1.0 - cos) + 0.1 * mse_rank

    return CosineRankLoss()


def build_loss_fn(loss_type: str = "ic_loss") -> Any:
    if loss_type == "cosine_rank":
        return build_cosine_rank_loss()
    return build_ic_loss()


def build_dl_model(
    architecture: str,
    *,
    input_dim: int,
    hidden_dim: int = 64,
    seq_len: int = 20,
    num_heads: int = 4,
    dropout: float = 0.1,
) -> Any:
    """Instantiate one of the 4 supported Quant Studio PyTorch architectures."""
    torch, nn, F = _import_torch()
    arch = architecture.strip().lower()
    h = max(8, int(hidden_dim))
    heads = max(1, min(int(num_heads), h))
    while h % heads != 0 and heads > 1:
        heads -= 1

    if arch == "mlp":
        class CrossSectionMLP(nn.Module):
            def __init__(self) -> None:
                super().__init__()
                self.in_proj = nn.Linear(input_dim, h)
                self.norm1 = nn.LayerNorm(h)
                self.fc2 = nn.Linear(h, h)
                self.norm2 = nn.LayerNorm(h)
                self.drop = nn.Dropout(dropout)
                self.head = nn.Linear(h, 1)

            def forward(self, x: Any, adj: Any = None) -> Any:
                # Accept (N, F) or (N, L, F) by taking the latest step
                if x.dim() == 3:
                    x = x[:, -1, :]
                z = F.gelu(self.norm1(self.in_proj(x)))
                z = self.drop(z)
                z = z + F.gelu(self.norm2(self.fc2(z)))
                return self.head(self.drop(z)).squeeze(-1)

        return CrossSectionMLP()

    if arch == "gru":
        class StockSeqGRU(nn.Module):
            def __init__(self) -> None:
                super().__init__()
                self.gru = nn.GRU(
                    input_size=input_dim,
                    hidden_size=h,
                    num_layers=2,
                    batch_first=True,
                    dropout=dropout if dropout > 0 else 0.0,
                )
                self.norm = nn.LayerNorm(h)
                self.head = nn.Linear(h, 1)

            def forward(self, x: Any, adj: Any = None) -> Any:
                if x.dim() == 2:
                    x = x.unsqueeze(1)
                out, _ = self.gru(x)
                last = self.norm(out[:, -1, :])
                return self.head(last).squeeze(-1)

        return StockSeqGRU()

    if arch == "transformer":
        class StockSeqTransformer(nn.Module):
            def __init__(self) -> None:
                super().__init__()
                self.in_proj = nn.Linear(input_dim, h)
                self.pos_emb = nn.Parameter(torch.zeros(1, max(1, seq_len), h))
                enc_layer = nn.TransformerEncoderLayer(
                    d_model=h,
                    nhead=heads,
                    dim_feedforward=h * 2,
                    dropout=dropout,
                    activation="gelu",
                    batch_first=True,
                    norm_first=True,
                )
                self.encoder = nn.TransformerEncoder(enc_layer, num_layers=2, enable_nested_tensor=False)
                self.norm = nn.LayerNorm(h)
                self.head = nn.Linear(h, 1)

            def forward(self, x: Any, adj: Any = None) -> Any:
                if x.dim() == 2:
                    x = x.unsqueeze(1)
                L = x.shape[1]
                pos = self.pos_emb[:, :L, :] if L <= self.pos_emb.shape[1] else F.interpolate(
                    self.pos_emb.transpose(1, 2), size=L, mode="linear", align_corners=False
                ).transpose(1, 2)
                z = self.in_proj(x) + pos
                z = self.encoder(z)
                last = self.norm(z[:, -1, :])
                return self.head(last).squeeze(-1)

        return StockSeqTransformer()

    if arch == "industry_chain_gat":
        class DenseGATLayer(nn.Module):
            def __init__(self, in_f: int, out_f: int, n_heads: int, drop: float) -> None:
                super().__init__()
                self.n_heads = n_heads
                self.head_dim = out_f // n_heads
                self.W = nn.Linear(in_f, self.head_dim * n_heads, bias=False)
                self.a_src = nn.Parameter(torch.empty(n_heads, self.head_dim))
                self.a_dst = nn.Parameter(torch.empty(n_heads, self.head_dim))
                nn.init.xavier_uniform_(self.a_src)
                nn.init.xavier_uniform_(self.a_dst)
                self.leaky_relu = nn.LeakyReLU(0.2)
                self.drop = nn.Dropout(drop)

            def forward(self, h_in: Any, adj_mask: Any) -> tuple[Any, Any]:
                # h_in: (N, in_f), adj_mask: (N, N) float/bool with self-loops >= 1
                N = h_in.shape[0]
                wh = self.W(h_in).view(N, self.n_heads, self.head_dim)  # (N, H, D)
                e_src = (wh * self.a_src.unsqueeze(0)).sum(dim=-1)      # (N, H)
                e_dst = (wh * self.a_dst.unsqueeze(0)).sum(dim=-1)      # (N, H)
                # Pairwise attention logits: (H, N, N)
                e = self.leaky_relu(e_src.transpose(0, 1).unsqueeze(2) + e_dst.transpose(0, 1).unsqueeze(1))
                mask = (adj_mask > 0).unsqueeze(0)  # (1, N, N)
                neg_inf = torch.finfo(e.dtype).min if e.dtype.is_floating_point else -1e9
                e_masked = torch.where(mask, e, torch.full_like(e, neg_inf))
                alpha = torch.softmax(e_masked, dim=-1)  # (H, N, N)
                alpha_drop = self.drop(alpha)
                # Aggregate: (H, N, N) @ (H, N, D) -> (H, N, D) -> (N, H*D)
                out = torch.bmm(alpha_drop, wh.transpose(0, 1)).transpose(0, 1).reshape(N, -1)
                return out, alpha.mean(dim=0)

        class IndustryChainGAT(nn.Module):
            def __init__(self) -> None:
                super().__init__()
                self.gat1 = DenseGATLayer(input_dim, h, heads, dropout)
                self.norm1 = nn.LayerNorm(h)
                self.gat2 = DenseGATLayer(h, h, heads, dropout)
                self.norm2 = nn.LayerNorm(h)
                self.head = nn.Linear(h, 1)
                self.last_attention: Any = None

            def forward(self, x: Any, adj: Any = None) -> Any:
                if x.dim() == 3:
                    x = x[:, -1, :]
                N = x.shape[0]
                eye = torch.eye(N, device=x.device, dtype=torch.float32)
                if adj is None:
                    adj_mask = eye
                else:
                    adj_mask = (adj.to(device=x.device, dtype=torch.float32) + eye).clamp(min=0.0)
                z1, _ = self.gat1(x, adj_mask)
                z1 = F.elu(self.norm1(z1))
                z2, attn = self.gat2(z1, adj_mask)
                z2 = self.norm2(z1 + F.elu(z2))
                self.last_attention = attn.detach()
                return self.head(z2).squeeze(-1)

        return IndustryChainGAT()

    raise ValueError(
        f"Unsupported DL architecture '{architecture}'. "
        "Supported: mlp, gru, transformer, industry_chain_gat."
    )
