"""Subida opcional de carpetas a S3 (usa el rol IAM de la instancia EC2 o tus credenciales locales)."""
import os
from pathlib import Path


def subir_directorio(bucket: str, carpeta_local: str, prefijo: str) -> int:
    import boto3  # import perezoso: solo se necesita si se usa S3
    s3 = boto3.client("s3", region_name=os.getenv("AWS_REGION", "us-east-1"))
    n = 0
    for p in Path(carpeta_local).rglob("*"):
        if p.is_file() and p.name != ".gitkeep":
            clave = f"{prefijo}/{p.relative_to(carpeta_local).as_posix()}"
            s3.upload_file(str(p), bucket, clave)
            n += 1
    print(f"[S3] {n} archivos subidos a s3://{bucket}/{prefijo}/")
    return n
