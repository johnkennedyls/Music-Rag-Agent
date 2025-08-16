# -*- coding: utf-8 -*-
# main.py (Ejemplo Backend FastAPI)

import os
import time
import traceback
from fastapi import FastAPI, Depends, HTTPException, status, Request
# --- NUEVO: Importar CORSMiddleware ---
from fastapi.middleware.cors import CORSMiddleware
# -------------------------------------
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel
from supabase import create_client, Client
from sentence_transformers import SentenceTransformer
import google.generativeai as genai
import torch
from dotenv import load_dotenv
import numpy as np
from typing import List, Dict, Optional
import uuid

# --- Cargar Variables de Entorno ---
load_dotenv()

SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY") # Usar Service Role Key para backend
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

# --- Validar Variables de Entorno ---
if not SUPABASE_URL or not SUPABASE_KEY:
    raise ValueError("SUPABASE_URL y SUPABASE_KEY deben estar definidos en .env")
if not GEMINI_API_KEY:
    raise ValueError("GEMINI_API_KEY debe estar definido en .env")

# --- Configuración ---
EMBEDDING_MODEL_NAME = 'all-MiniLM-L6-v2'
EMBEDDING_DIM = 384
N_CANCIONES_SIMILARES = 5
N_TURNOS_SIMILARES_PARA_PID = 0 # Mantener en 0 si el índice no funciona bien

# --- Inicialización de Clientes y Modelos (Global) ---
supabase: Client | None = None
embedding_model: SentenceTransformer | None = None
device: str = 'cpu'

try:
    supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
    print("Cliente Supabase inicializado.")
    # --- CORRECCIÓN: Configurar Gemini aquí ---
    genai.configure(api_key=GEMINI_API_KEY)
    print("Cliente Gemini inicializado y configurado.")
    # ------------------------------------------
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    print(f"Cargando modelo de embeddings en: {device}...")
    embedding_model = SentenceTransformer(EMBEDDING_MODEL_NAME, device=device)
    print("Modelo de embeddings cargado.")
except Exception as e:
    print(f"Error durante la inicialización: {e}")
    traceback.print_exc()


# --- Modelo Pydantic para la entrada de la API ---
class QueryRequest(BaseModel):
    query: str
    query_lang: str = "es"
    search_lang: str = "en"

# --- Autenticación (Obtener Usuario de Supabase desde Token) ---
async def get_current_user(request: Request) -> Optional[Dict]:
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        print("Advertencia: No se proporcionó token de autorización.")
        return None
    parts = auth_header.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        print("Advertencia: Formato de token inválido.")
        return None
    token = parts[1]
    if not supabase:
         raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Supabase client not initialized")
    try:
        response = supabase.auth.get_user(token)
        return response.user.dict() if response and response.user else None
    except Exception as e:
        print(f"Error validando token con Supabase: {e}")
        return None


# --- Inicializar FastAPI ---
app = FastAPI(title="API Recomendador Musical RAG")

# --- Configuración de CORS ---
origins = [
    "http://localhost:3000", # Origen común para React local
    "http://localhost:5173", # Origen común para Vite local
    # Añade aquí la URL de tu frontend desplegado si lo tienes
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Funciones de Lógica RAG ---

def generar_embedding(texto: str) -> list[float] | None:
    if not embedding_model or not texto: return None
    try:
        embedding = embedding_model.encode(texto, device=device)
        return embedding.tolist()
    except Exception as e:
        print(f"Error generando embedding: {e}")
        return None

def buscar_canciones(texto_consulta: str, limite: int) -> list[dict]:
    if not supabase or not embedding_model: return []
    embedding_consulta = generar_embedding(texto_consulta)
    if not embedding_consulta: return []
    try:
        response = supabase.rpc('buscar_canciones_similares', {'embedding_consulta': embedding_consulta, 'limite_resultados': limite}).execute()
        if hasattr(response, 'error') and response.error: print(f"Error Supabase (canciones): {response.error}"); return []
        return response.data
    except Exception as e: print(f"Error RPC (canciones): {e}"); return []

def buscar_pid_conversacion_similar(texto_consulta: str) -> str | None:
    if not supabase or not embedding_model: return None
    embedding_consulta = generar_embedding(texto_consulta)
    if not embedding_consulta: return None
    try:
        response = supabase.rpc('buscar_turnos_similares', {'embedding_consulta': embedding_consulta, 'rol_buscado': 'user', 'limite_resultados': 1}).execute()
        if hasattr(response, 'error') and response.error:
            if '57014' in str(response.error): print("Timeout buscando PID (falta índice).")
            else: print(f"Error Supabase (PID): {response.error}")
            return None
        if response.data and response.data[0].get('pid'): return response.data[0]['pid']
        return None
    except Exception as e:
        if 'timeout' in str(e).lower() or ('57014' in str(e)): print("Timeout buscando PID (falta índice).")
        else: print(f"Error RPC (PID): {e}")
        return None

def obtener_conversacion_completa(pid_buscado: str) -> list[dict] | None:
    if not supabase or not pid_buscado: return None
    try:
        response = supabase.table("conversaciones").select("rol, contenido, turno").eq("pid", pid_buscado).order("turno", desc=False).execute()
        if hasattr(response, 'error') and response.error: print(f"Error obteniendo conv {pid_buscado}: {response.error}"); return None
        return response.data
    except Exception as e: print(f"Error crítico obteniendo conv {pid_buscado}: {e}"); return None

def obtener_historial_reciente(user_id: str, limite: int = 5) -> list[dict]:
    if not supabase or not user_id: return []
    try:
        response = supabase.table("historial_consultas").select("consulta_original_es, respuesta_llm").eq("user_id", user_id).order("timestamp", desc=True).limit(limite).execute()
        return response.data if response.data else []
    except Exception as e:
        print(f"Error obteniendo historial para user {user_id}: {e}")
        return []


def crear_prompt_para_gemini(
    consulta_original_usuario: str,
    consulta_busqueda: str,
    canciones_encontradas: list[dict],
    conversacion_completa_contexto: list[dict] | None,
    historial_usuario: list[dict] | None
    ) -> str:
    prompt = f"Eres un asistente experto en recomendación de música. Tu objetivo es dar recomendaciones musicales concretas (canción y artista) basadas en la consulta del usuario y el contexto proporcionado. no hagas preguntas aclaratorias, sé directo en tu recomendación dando un poco de información del contexto y del historial, en un lenguaje formal y atractivo.\n\n"
    prompt += f"Consulta Actual del Usuario (en español): \"{consulta_original_usuario}\"\n\n"

    if historial_usuario:
        prompt += "Historial Reciente del Usuario (Consultas y Respuestas Anteriores):\n---\n"
        for i, item in enumerate(reversed(historial_usuario)):
            q = item.get('consulta_original_es', 'N/A')
            r = item.get('respuesta_llm', 'N/A')
            prompt += f"Usuario (hace {i+1}): {q}\n"
            prompt += f"Asistente (hace {i+1}): {r}\n"
        prompt += "---\n\n"

    if canciones_encontradas:
        prompt += "Contexto de Canciones Similares Encontradas (datos en inglés):\n"
        for i, cancion in enumerate(canciones_encontradas):
            nombre = cancion.get('nombre', 'Unknown')
            artista = cancion.get('artistas', 'Unknown')
            artista_limpio = artista.replace('[', '').replace(']', '').replace("'", "").strip()
            similitud = cancion.get('similitud', 0)
            prompt += f"- Song {i+1}: {nombre} by {artista_limpio} (Similarity: {similitud:.2f})\n"
        prompt += "\n"
    else:
        prompt += "No se encontraron canciones directamente similares en la base de datos para esta consulta.\n\n"

    if N_TURNOS_SIMILARES_PARA_PID > 0 and conversacion_completa_contexto:
        prompt += "Contexto de una Conversación Similar Anterior Completa (en inglés):\n---\n"
        for turno in conversacion_completa_contexto:
            rol = turno.get('rol', 'desconocido').upper()
            contenido = turno.get('contenido', '')
            if rol == 'MUSIC': prompt += f"[{rol}] -> Track ID: {contenido}\n"
            else: prompt += f"[{rol}]: {contenido}\n"
        prompt += "---\n\n"
    elif N_TURNOS_SIMILARES_PARA_PID > 0 and not conversacion_completa_contexto:
         prompt += "No se encontró una conversación similar completa relevante en la base de datos.\n\n"

    if not canciones_encontradas and not conversacion_completa_contexto and not historial_usuario:
         prompt += "No se encontró contexto relevante. Intenta responder basándote en la consulta actual del usuario y tu conocimiento general.\n\n"

    prompt += "Basándote en la consulta actual del usuario, su historial reciente (si existe), y el contexto recuperado (canciones y/o conversación similar), genera una respuesta útil y amigable EN ESPAÑOL."
    prompt += "\nRespuesta del Asistente (en español):"
    return prompt

# --- CORRECCIÓN: Eliminar la verificación 'genai.api_key' ---
def obtener_recomendacion_gemini(prompt: str) -> str:
    """Llama a la API de Gemini para obtener la recomendación."""
    # La configuración se hizo al inicio con genai.configure()
    # if not genai.api_key: # <-- LÍNEA ELIMINADA
    #      return "Error: La API Key de Gemini no está configurada correctamente."
    try:
        model = genai.GenerativeModel('gemini-1.5-flash')
        generation_config = genai.types.GenerationConfig()
        response = model.generate_content(prompt, generation_config=generation_config)
        try:
            return response.text
        except ValueError:
            block_reason = "Desconocido"; safety_ratings = "No disponibles"
            if response.prompt_feedback:
                 block_reason = response.prompt_feedback.block_reason or block_reason
                 safety_ratings = response.prompt_feedback.safety_ratings or safety_ratings
            print(f"Advertencia: Gemini bloqueó la respuesta. Razón: {block_reason}")
            return f"Lo siento, no pude generar una respuesta adecuada (Razón: {block_reason})."
        except Exception as access_error:
             print(f"Error accediendo al texto de la respuesta de Gemini: {access_error}")
             return "Lo siento, hubo un problema al procesar la respuesta de Gemini."
    except Exception as e:
        print(f"Error llamando a la API de Gemini: {e}")
        traceback.print_exc()
        return "Lo siento, tuve un problema al generar la recomendación."
# ----------------------------------------------------------------

def registrar_consulta_historial(
    user_id: str, consulta_es: str, consulta_en: str,
    canciones_ctx: list[dict] | None, pid_conv_ctx: str | None, respuesta: str
    ):
    if not supabase or not user_id:
        print("Error: Cliente Supabase o User ID no disponible. No se puede registrar historial.")
        return
    ids_canciones = [c.get('id') for c in canciones_ctx if c.get('id')] if canciones_ctx else []
    try:
        data_to_insert = {
            "user_id": user_id, "consulta_original_es": consulta_es,
            "consulta_busqueda_en": consulta_en, "canciones_recuperadas_ids": ids_canciones,
            "pid_conversacion_recuperada": pid_conv_ctx, "respuesta_llm": respuesta
        }
        response = supabase.table("historial_consultas").insert(data_to_insert).execute()
        if hasattr(response, 'error') and response.error:
            print(f"Error al registrar consulta en historial: {response.error}")
    except Exception as e:
        print(f"Error crítico registrando historial: {e}")
        traceback.print_exc()


# --- Endpoint de la API ---
@app.post("/recommend")
async def recommend_music(query_request: QueryRequest, current_user: Optional[Dict] = Depends(get_current_user)):
    """Endpoint principal para obtener recomendaciones."""

    user_id = None
    if current_user:
        user_id = current_user.get("id")
        print(f"Usuario autenticado: {user_id}")
    else:
         raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Se requiere autenticación")

    consulta_original = query_request.query
    consulta_busqueda = consulta_original if query_request.query_lang == query_request.search_lang else f"Translate to {query_request.search_lang}: {consulta_original}" # Placeholder

    # 1. Obtener historial
    historial_reciente = obtener_historial_reciente(user_id) if user_id else []

    # 2. Buscar canciones
    canciones_contexto = buscar_canciones(consulta_busqueda, N_CANCIONES_SIMILARES)

    # 3. Buscar conversación (si está activado)
    pid_encontrado = None
    conversacion_completa = None
    if N_TURNOS_SIMILARES_PARA_PID > 0:
        pid_encontrado = buscar_pid_conversacion_similar(consulta_busqueda)
        if pid_encontrado:
            conversacion_completa = obtener_conversacion_completa(pid_encontrado)

    # 4. Crear prompt
    prompt = crear_prompt_para_gemini(
        consulta_original_usuario=consulta_original,
        consulta_busqueda=consulta_busqueda,
        canciones_encontradas=canciones_contexto,
        conversacion_completa_contexto=conversacion_completa,
        historial_usuario=historial_reciente
    )

    # 5. Llamar a Gemini
    respuesta_llm = obtener_recomendacion_gemini(prompt)

    # 6. Registrar en historial
    if user_id:
        registrar_consulta_historial(
            user_id=user_id,
            consulta_es=consulta_original,
            consulta_en=consulta_busqueda,
            canciones_ctx=canciones_contexto,
            pid_conv_ctx=pid_encontrado,
            respuesta=respuesta_llm
        )

    return {"recommendation": respuesta_llm}

# --- Punto de entrada para ejecutar con Uvicorn (opcional) ---
if __name__ == "__main__":
    import uvicorn
    print("Iniciando servidor FastAPI en http://127.0.0.1:8000")
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
