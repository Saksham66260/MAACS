import { useCallback, useEffect, useRef, useState } from "react";
import { fetchBlob } from "@/services/api";

export function useAsync<T>(loader: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const loaderRef = useRef(loader);
  loaderRef.current = loader;
  const active = useRef(0);

  const reload = useCallback(async (silent = false) => {
    const ticket = ++active.current;
    if (!silent) setLoading(true);
    try {
      const value = await loaderRef.current();
      if (ticket === active.current) {
        setData(value);
        setError(null);
      }
    } catch (exc) {
      if (ticket === active.current) setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      if (ticket === active.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    reload();
  }, deps);

  return { data, error, loading, reload, setData };
}

export function useInterval(callback: () => void, delay: number | null) {
  const saved = useRef(callback);
  saved.current = callback;
  useEffect(() => {
    if (delay === null) return;
    const id = window.setInterval(() => saved.current(), delay);
    return () => window.clearInterval(id);
  }, [delay]);
}

const cache = new Map<string, Promise<string>>();

export function useAuthedImage(path: string | null | undefined) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!path) {
      setUrl(null);
      return;
    }
    let cancelled = false;
    let promise = cache.get(path);
    if (!promise) {
      promise = fetchBlob(path).then((blob) => URL.createObjectURL(blob));
      cache.set(path, promise);
      promise.catch(() => cache.delete(path));
    }
    promise
      .then((value) => {
        if (!cancelled) {
          setUrl(value);
          setFailed(false);
        }
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [path]);
  return { url, failed };
}

export function invalidateImage(prefix: string) {
  for (const key of Array.from(cache.keys())) {
    if (key.startsWith(prefix)) cache.delete(key);
  }
}
