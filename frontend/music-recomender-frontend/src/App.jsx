// src/App.js
import React, { useState, useEffect } from 'react';
import { createClient } from '@supabase/supabase-js';
import './App.css';
// --- Configuración de Supabase (Usar claves públicas 'anon') ---
// ¡¡¡ REEMPLAZA CON TUS VALORES REALES (Clave Anon, NO Service Role) !!!
const SUPABASE_URL = 'https://phiwlbnnhdwrvgpbajul.supabase.co';
const SUPABASE_ANON_KEY = 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InBoaXdsYm5uaGR3cnZncGJhanVsIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NDU2MzAwNDQsImV4cCI6MjA2MTIwNjA0NH0.WtbqA_yBfOcIue_W8iarr3EPxUIrXm9OAX-4GKEWZJM';
// -------------------------------------------------------------

// --- URL de tu Backend FastAPI ---
// Si ejecutas localmente: 'http://localhost:8000'
// Si despliegas el backend, usa esa URL.
const BACKEND_URL = 'http://localhost:8000'; // Ajusta si es necesario
// --------------------------------

// Crear cliente Supabase para el frontend
const supabase = createClient(SUPABASE_URL, SUPABASE_ANON_KEY);

function App() {
  const [session, setSession] = useState(null);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loadingAuth, setLoadingAuth] = useState(false);
  const [authError, setAuthError] = useState('');

  const [query, setQuery] = useState('');
  const [recommendation, setRecommendation] = useState('');
  const [loadingRec, setLoadingRec] = useState(false);
  const [recError, setRecError] = useState('');

  // Efecto para manejar la sesión de usuario
  useEffect(() => {
    // Obtener sesión inicial
    supabase.auth.getSession().then(({ data: { session } }) => {
      setSession(session);
      console.log("Sesión inicial:", session);
    });

    // Escuchar cambios en el estado de autenticación
    const { data: { subscription } } = supabase.auth.onAuthStateChange((_event, session) => {
      setSession(session);
      console.log("Cambio de estado Auth:", _event, session);
      // Limpiar errores al cambiar estado
      setAuthError('');
    });

    // Limpiar suscripción al desmontar
    return () => subscription.unsubscribe();
  }, []);

  // --- Funciones de Autenticación ---
  const handleLogin = async (e) => {
    e.preventDefault();
    setLoadingAuth(true);
    setAuthError('');
    try {
      const { data, error } = await supabase.auth.signInWithPassword({
        email: email,
        password: password,
      });
      if (error) throw error;
      // setSession se actualizará automáticamente por el listener onAuthStateChange
      console.log('Login exitoso:', data);
    } catch (error) {
      console.error("Error en login:", error);
      setAuthError(error.error_description || error.message);
    } finally {
      setLoadingAuth(false);
    }
  };

  const handleSignup = async (e) => {
    e.preventDefault();
    setLoadingAuth(true);
    setAuthError('');
    try {
      const { data, error } = await supabase.auth.signUp({
        email: email,
        password: password,
        // Opciones adicionales si quieres añadir datos al registrarse
        // options: {
        //   data: { username: 'nuevo_usuario' } // Ejemplo para tabla 'perfiles'
        // }
      });
      if (error) throw error;
      // Podrías necesitar confirmación por email dependiendo de tu config de Supabase
      alert('¡Registro exitoso! Revisa tu email para confirmar si es necesario.');
      console.log('Signup exitoso:', data);
      // No establece sesión automáticamente hasta confirmar (si es necesario)
    } catch (error) {
      console.error("Error en signup:", error);
      setAuthError(error.error_description || error.message);
    } finally {
      setLoadingAuth(false);
    }
  };

  const handleLogout = async () => {
    setLoadingAuth(true);
    try {
      const { error } = await supabase.auth.signOut();
      if (error) throw error;
      // setSession(null) se actualizará por el listener
      console.log('Logout exitoso');
      setRecommendation(''); // Limpiar recomendación al salir
      setQuery('');
    } catch (error) {
      console.error("Error en logout:", error);
      setAuthError(error.error_description || error.message);
    } finally {
      setLoadingAuth(false);
    }
  };


  // --- Función para Obtener Recomendación ---
  const getRecommendation = async (e) => {
     e.preventDefault();
     if (!query.trim() || !session) {
         setRecError('Por favor, ingresa una consulta y asegúrate de haber iniciado sesión.');
         return;
     }
     setLoadingRec(true);
     setRecommendation('');
     setRecError('');

     try {
         const response = await fetch(`${BACKEND_URL}/recommend`, {
             method: 'POST',
             headers: {
                 'Content-Type': 'application/json',
                 // Enviar el token de acceso de Supabase para autenticar al usuario en el backend
                 'Authorization': `Bearer ${session.access_token}`
             },
             body: JSON.stringify({
                 query: query,
                 query_lang: "es", // Asumir consulta en español desde el frontend
                 search_lang: "en" // Backend buscará en inglés
             })
         });

         if (!response.ok) {
             const errorData = await response.json();
             throw new Error(errorData.detail || `Error del servidor: ${response.status}`);
         }

         const data = await response.json();
         setRecommendation(data.recommendation);

     } catch (error) {
         console.error("Error obteniendo recomendación:", error);
         setRecError(`Error al obtener recomendación: ${error.message}`);
     } finally {
         setLoadingRec(false);
     }
  };


  // --- Renderizado ---
  return (
    <div className="container">
      <h1> Final Music Recomender</h1>

      {!session ? (
        <div className="auth-container">
          <h2>Iniciar Sesión / Registrarse</h2>
          <form onSubmit={handleLogin}>
            <input
              type="email"
              placeholder="Email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
            <input
              type="password"
              placeholder="Contraseña"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
            <div className="button-group">
                 <button type="submit" disabled={loadingAuth}>
                    {loadingAuth ? 'Ingresando...' : 'Iniciar Sesión'}
                 </button>
                 <button type="button" onClick={handleSignup} disabled={loadingAuth}>
                    {loadingAuth ? 'Registrando...' : 'Registrarse'}
                 </button>
            </div>

            {authError && <p className="error-message">{authError}</p>}
          </form>
        </div>
      ) : (
        <div className="recommender-container">
          <p>¡Hola, {session.user.email}!</p>
          <button onClick={handleLogout} disabled={loadingAuth}>
             {loadingAuth ? 'Cerrando...' : 'Cerrar Sesión'}
          </button>

          <form onSubmit={getRecommendation} className="query-form">
            <label htmlFor="queryInput">¿Qué tipo de música buscas hoy?</label>
            <textarea
               id="queryInput"
               rows="3"
               placeholder="Ej: Música pop animada, rock clásico en español, algo tranquilo para estudiar..."
               value={query}
               onChange={(e) => setQuery(e.target.value)}
               required
            />
            <button type="submit" disabled={loadingRec}>
              {loadingRec ? 'Buscando...' : 'Obtener Recomendación'}
            </button>
            {recError && <p className="error-message">{recError}</p>}
          </form>

          {loadingRec && <p>Obteniendo recomendación...</p>}

          {recommendation && (
            <div className="recommendation-result">
              <h2>Recomendación:</h2>
              <pre>{recommendation}</pre> {/* Usar <pre> para el formato */}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default App;

