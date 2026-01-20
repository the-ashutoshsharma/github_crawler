import pickle
import logging
import hashlib
import asyncio
import numpy as np
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple, cast
from concurrent.futures import ThreadPoolExecutor

import faiss
from sentence_transformers import SentenceTransformer

from config.settings import settings
from utils.text_cleaner import text_cleaner

logger = logging.getLogger("gh_crawler")

class VectorStore:
    """
    Async-safe semantic search using FAISS and local embeddings.
    """

    # Constants
    DIMENSION = 384  # all-MiniLM-L6-v2
    MAX_BATCH_SIZE = 128
    AUTO_SAVE_INTERVAL = 100
    MODEL_VERSION = "v1.0"

    def __init__(self):
        self.index_path = settings.VECTOR_INDEX_PATH
        self.metadata_path = self.index_path.with_suffix(".pkl")
        
        self._model: Optional[SentenceTransformer] = None
        
        # Initialize containers
        self._metadata: Dict[int, Dict[str, Any]] = {}
        self._text_hashes: set = set()
        self._addition_counter = 0
        
        # Thread pool
        self._executor = ThreadPoolExecutor(max_workers=2)
        
        # Initialize Index immediately to avoid "None" attribute errors
        # Type typed as Any because FAISS bindings confuse static analyzers
        self._index: Any = None 
        self._load_store()

    @property
    def model(self) -> SentenceTransformer:
        """Lazy load embedding model."""
        if self._model is None:
            logger.info(f"Loading embedding model: {settings.EMBEDDING_MODEL_NAME}...")
            self._model = SentenceTransformer(settings.EMBEDDING_MODEL_NAME)
            logger.info("Model loaded successfully")
        return self._model

    def _load_store(self):
        """Load FAISS index and metadata from disk."""
        if self.index_path.exists() and self.metadata_path.exists():
            try:
                self._index = faiss.read_index(str(self.index_path))
                
                with open(self.metadata_path, "rb") as f:
                    data = pickle.load(f)
                    
                # Version check
                if data.get("version") != self.MODEL_VERSION:
                    logger.warning(
                        f"Model version mismatch. Expected {self.MODEL_VERSION}, "
                        f"got {data.get('version')}. Rebuilding index."
                    )
                    self._create_new_index()
                    return
                
                self._metadata = data.get("metadata", {})
                self._text_hashes = set(data.get("hashes", []))
                
                logger.info(f"Loaded vector store: {self._index.ntotal} vectors")
            except Exception as e:
                logger.error(f"Failed to load vector store: {e}", exc_info=True)
                self._create_new_index()
        else:
            self._create_new_index()

    def _create_new_index(self):
        """Create optimized FAISS index."""
        # We use IndexFlatIP (Inner Product) which is equivalent to Cosine Similarity
        # if vectors are normalized.
        # Wrapped in IndexIDMap to allow custom IDs (mapping to DB IDs).
        self._index = faiss.IndexIDMap(faiss.IndexFlatIP(self.DIMENSION))
        
        self._metadata = {}
        self._text_hashes = set()
        logger.info("Created new empty vector store")

    def _compute_text_hash(self, text: str) -> str:
        """Compute hash for duplicate detection."""
        return hashlib.md5(text.encode()).hexdigest()

    async def add_texts(
        self,
        texts: List[str],
        metadatas: List[Dict[str, Any]],
        skip_duplicates: bool = True
    ) -> bool:
        """Add texts to vector store (async-safe)."""
        if not texts or len(texts) != len(metadatas):
            return False

        # Run in thread pool to avoid blocking event loop
        return await asyncio.to_thread(
            self._add_texts_sync,
            texts,
            metadatas,
            skip_duplicates
        )

    def _add_texts_sync(
        self,
        texts: List[str],
        metadatas: List[Dict[str, Any]],
        skip_duplicates: bool
    ) -> bool:
        """Synchronous implementation of add_texts."""
        # 1. Clean and filter
        clean_texts = [text_cleaner.clean(t) for t in texts]
        
        valid_data = []
        for text, meta in zip(clean_texts, metadatas):
            if not text.strip():
                continue
            
            # Duplicate check
            text_hash = self._compute_text_hash(text)
            if skip_duplicates and text_hash in self._text_hashes:
                continue
            
            valid_data.append((text, meta, text_hash))
        
        if not valid_data:
            return False

        # 2. Process in batches
        total_added = 0
        
        # Logic to handle batching
        for i in range(0, len(valid_data), self.MAX_BATCH_SIZE):
            chunk = valid_data[i:i + self.MAX_BATCH_SIZE]
            if self._add_batch(chunk):
                total_added += len(chunk)

        # 3. Auto-save check
        self._addition_counter += total_added
        if self._addition_counter >= self.AUTO_SAVE_INTERVAL:
            logger.info(f"Auto-saving after {self._addition_counter} additions")
            self.save()
            self._addition_counter = 0
        
        return total_added > 0

    def _add_batch(self, batch: List[Tuple[str, Dict, str]]) -> bool:
        """Add a single batch to FAISS."""
        texts, metas, hashes = zip(*batch)
        
        try:
            # Generate embeddings
            embeddings = self.model.encode(
                list(texts),
                batch_size=min(len(texts), 32),
                show_progress_bar=False,
                convert_to_numpy=True,
                normalize_embeddings=True
            )

            # Check for empty index just in case
            if self._index is None:
                self._create_new_index()

            # Generate IDs based on current ntotal
            start_id = self._index.ntotal
            ids = np.arange(start_id, start_id + len(texts)).astype('int64')

            # Add to FAISS
            self._index.add_with_ids(embeddings, ids)

            # Update metadata
            for vec_id, meta, text, text_hash in zip(ids, metas, texts, hashes):
                meta_copy = meta.copy()
                meta_copy["text_preview"] = text_cleaner.truncate(text, 200)
                meta_copy["text_hash"] = text_hash
                
                self._metadata[int(vec_id)] = meta_copy
                self._text_hashes.add(text_hash)

            return True

        except Exception as e:
            logger.error(f"Failed to add batch: {e}", exc_info=True)
            return False

    async def search(
        self,
        query: str,
        top_k: int = 5,
        filter_repo_id: Optional[int] = None,
        min_score: float = 0.5
    ) -> List[Dict[str, Any]]:
        """Semantic search (async-safe)."""
        # Defensive check
        if self._index is None or self._index.ntotal == 0:
            return []
            
        if not query.strip():
            return []

        return await asyncio.to_thread(
            self._search_sync,
            query,
            top_k,
            filter_repo_id,
            min_score
        )

    def _search_sync(
        self,
        query: str,
        top_k: int,
        filter_repo_id: Optional[int],
        min_score: float
    ) -> List[Dict[str, Any]]:
        """Synchronous search implementation."""
        # Embed query
        query_vec = self.model.encode(
            [text_cleaner.clean(query)],
            convert_to_numpy=True,
            normalize_embeddings=True
        )

        # Search with over-fetch for filtering
        # We ensure we don't ask for more vectors than exist
        search_k = min(top_k * 5 if filter_repo_id else top_k, self._index.ntotal)
        
        if search_k == 0:
            return []
            
        scores, indices = self._index.search(query_vec, search_k)

        results = []
        # Check if indices[0] exists and is iterable
        if len(indices) > 0 and len(scores) > 0:
            for score, idx in zip(scores[0], indices[0]):
                if idx == -1 or score < min_score:
                    continue
                
                meta = self._metadata.get(int(idx))
                if not meta:
                    continue

                # Apply filter
                if filter_repo_id and meta.get("repo_id") != filter_repo_id:
                    continue

                results.append({
                    "score": float(score),
                    "metadata": meta
                })
                
                if len(results) >= top_k:
                    break

        return results

    def save(self):
        """Persist index and metadata to disk."""
        if self._index is None:
            return

        try:
            # Save FAISS index
            faiss.write_index(self._index, str(self.index_path))
            
            # Save metadata with version
            data = {
                "version": self.MODEL_VERSION,
                "metadata": self._metadata,
                "hashes": list(self._text_hashes)
            }
            
            with open(self.metadata_path, "wb") as f:
                pickle.dump(data, f)
            
            logger.info(f"Vector store saved: {self._index.ntotal} vectors")
        except Exception as e:
            logger.error(f"Failed to save vector store: {e}", exc_info=True)

    def cleanup(self):
        """Release resources."""
        if self._model:
            del self._model
            self._model = None
        
        self._executor.shutdown(wait=True)
        logger.info("Vector store cleanup complete")

# Singleton
vector_store = VectorStore()