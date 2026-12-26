"""Unified scikit-learn preprocessing pipelines shared identically between training and live inference."""
from __future__ import annotations

from typing import List, Optional
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, RobustScaler

from app.ml.config import ALL_MODEL_FEATURES, CATEGORICAL_FEATURES, NUMERIC_FEATURES


def prepare_feature_frame(
    records: pd.DataFrame | List[dict],
    *,
    numeric_cols: Optional[List[str]] = None,
    categorical_cols: Optional[List[str]] = None,
) -> pd.DataFrame:
    """Cast numeric and categorical columns cleanly so inference never breaks on missing/null values."""
    num_cols = numeric_cols or list(NUMERIC_FEATURES)
    cat_cols = categorical_cols or list(CATEGORICAL_FEATURES)
    cols = num_cols + cat_cols

    df = records.copy() if isinstance(records, pd.DataFrame) else pd.DataFrame(records)
    for c in cols:
        if c not in df.columns:
            df[c] = np.nan if c in num_cols else "UNKNOWN"

    for c in num_cols:
        df[c] = pd.to_numeric(df[c], errors="coerce").replace([np.inf, -np.inf], np.nan)
    for c in cat_cols:
        df[c] = df[c].fillna("UNKNOWN").astype(str).str.strip().replace({"": "UNKNOWN", "None": "UNKNOWN"})

    return df[cols]


def build_preprocessor(
    *,
    numeric_cols: Optional[List[str]] = None,
    categorical_cols: Optional[List[str]] = None,
    scale_numeric: bool = True,
) -> ColumnTransformer:
    """
    Create ColumnTransformer that handles missing numeric/categorical data and unseen categories cleanly.
    Outputs dense float arrays compatible with linear, forest, and histogram GBDT models.
    """
    num_cols = numeric_cols or list(NUMERIC_FEATURES)
    cat_cols = categorical_cols or list(CATEGORICAL_FEATURES)

    num_steps = [("imputer", SimpleImputer(strategy="median"))]
    if scale_numeric:
        num_steps.append(("scaler", RobustScaler()))

    num_pipe = Pipeline(steps=num_steps)
    cat_pipe = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="constant", fill_value="UNKNOWN")),
            ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
        ]
    )

    return ColumnTransformer(
        transformers=[
            ("num", num_pipe, num_cols),
            ("cat", cat_pipe, cat_cols),
        ],
        remainder="drop",
        sparse_threshold=0.0,
    )


def canonical_feature_count() -> int:
    return len(ALL_MODEL_FEATURES)
