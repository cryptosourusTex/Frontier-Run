# 05 — OUTPUT CONTRACT · Advisory integration

Emit versioned producer/consumer contracts, frozen golden and hostile fixtures,
producer and consumer candidate commits, offline gate receipts, and a byte-identical
pre/post graph non-mutation receipt.

The terminal command is defined by `X-02` as:

```bash
python scripts/run_cross_project_gate.py --offline
```

Done means the offline advisory journey passes. It does not authorize graph mutation
or live model/release promotion.

