import fitz  # PyMuPDF
import os

import requests # <--- NUEVA IMPORTACIÓN NECESARIA
import json     # <--- NUEVA IMPORTACIÓN NECESARIA

# Importar el modelo para poder crear/buscar programas
from .models import PostgraduateProgram

def extract_text_from_pdf(pdf_path, max_pages=8):
    """
    Abre un archivo PDF y extrae el texto de las primeras `max_pages`.
    Retorna el texto limpio concatenado.
    """
    text_content = ""
    
    try:
        # Verificamos que el archivo exista antes de intentar abrirlo
        if not os.path.exists(pdf_path):
            raise FileNotFoundError(f"El archivo no existe en la ruta: {pdf_path}")

        # Abrimos el documento PDF
        doc = fitz.open(pdf_path)
        
        # Iteramos solo sobre las páginas necesarias (o menos si el PDF es corto)
        # min() asegura que si el PDF tiene 3 páginas, no intente leer la 8 y falle.
        num_pages_to_read = min(len(doc), max_pages)
        
        for page_num in range(num_pages_to_read):
            page = doc.load_page(page_num)
            text_content += page.get_text() + "\n"
            
        doc.close()
        return text_content

    except Exception as e:
        print(f"Error al leer el PDF: {e}")
        return None

def find_best_matching_program(program_text):
    """
    Busca el mejor programa coincidente en la base de datos sin crear nuevos registros.
    
    Args:
        program_text: Texto del programa extraído por el AI
    
    Returns:
        Una instancia de PostgraduateProgram o None si no encuentra coincidencia
    """
    if not program_text or program_text == "null":
        return None
    
    # Normalizar el texto: eliminar espacios, convertir a minúsculas
    program_text = program_text.strip().lower()
    
    try:
        # Obtener todos los programas existentes
        all_programs = PostgraduateProgram.objects.all()
        
        # 1. Búsqueda exacta (normalizada)
        for program in all_programs:
            if program.name.lower() == program_text:
                print(f"✅ Coincidencia exacta: {program.name}")
                return program
        
        # 2. Búsqueda por palabras clave importantes
        # Extraer palabras clave del texto del AI
        keywords = set(program_text.replace(".", "").split())
        
        best_match = None
        best_score = 0
        
        for program in all_programs:
            program_keywords = set(program.name.lower().replace(".", "").split())
            
            # Calcular coincidencias (número de palabras en común)
            common_words = keywords.intersection(program_keywords)
            score = len(common_words)
            
            # Dar peso extra si coinciden el tipo (Maestría/Doctorado) y área
            if any(word in ["maestría", "maestria"] for word in keywords) and \
               any(word in ["maestría", "maestria"] for word in program_keywords):
                score += 2
            if "doctorado" in keywords and "doctorado" in program_keywords:
                score += 2
            
            if score > best_score:
                best_score = score
                best_match = program
        
        # Solo retornar si encontramos al menos 3 palabras en común
        if best_score >= 3:
            print(f"📌 Mejor coincidencia ({best_score} pts): '{program_text}' → {best_match.name}")
            return best_match
        else:
            print(f"⚠️ No se encontró coincidencia suficiente para: '{program_text}'")
            print(f"   Programas disponibles: {[p.name for p in all_programs]}")
            return None
            
    except Exception as e:
        print(f"❌ Error al buscar programa '{program_text}': {e}")
        return None

def analyze_text_with_ollama(text_content):
    """
    Envía el texto extraído a Ollama (gemma3:4b) y solicita una salida en formato JSON
    con los metadatos de la tesis.
    """
    url = "http://localhost:11434/api/generate"
    
    # 1. Definición del Prompt (Ingeniería de Prompts)
    system_instruction = "Eres un motor de extracción de datos estricto. Tu única función es extraer información literal de textos académicos para una base de datos. No eres un redactor ni un asistente conversacional."
    # Le damos instrucciones estrictas para que solo responda con JSON.
    prompt = f"""
    Analiza el siguiente texto crudo de una tesis. Tu objetivo es extraer metadatos específicos.
    
    ### REGLAS DE EXTRACCIÓN (CRÍTICAS)
    1. **EXTRACCIÓN LITERAL:** Para 'Titulo' y 'Resumen', copia el texto EXACTAMENTE como aparece en el documento. NO inventes, NO corrijas, NO completes frases.
    2. **PROHIBIDO RESUMIR:** En el campo 'Resumen', copia todo el contenido del apartado. Si es largo, CÓPIALO TODO.
    3. **NULL:** Si un campo (como Codirector) no aparece explícitamente, usa null.
    4. **PROGRAM (CRÍTICO - SIGUE ESTAS INSTRUCCIONES EXACTAMENTE):** 
       - Busca la frase clave: "como requisito para la obtención del grado de"
       - Después de esta frase encontrarás el programa completo del estudiante
       - NORMALIZA siguiendo estos pasos:
         a) Cambia el género de la persona al género del programa:
            * "Maestra" → "Maestría"
            * "Doctor" → "Doctorado"
         b) Estandariza las abreviaturas:
            * "Ing." debe mantenerse como "Ing."
            * Si ves "Ingeniería" escrito completo, cámbialo a "Ing."
         c) Agrega "en" donde sea necesario según estos formatos:
            * "Maestría en Ciencias de Ing. [Área]"
            * "Doctorado en Ciencias de Ing. [Área]"
            * "Maestría en Ciencias de la Computación"
            * "Doctorado en Ciencias de la Computación"
            * "Maestría en Ciencias en Ing. [Área]"
            * "Doctorado en Ciencias en Ing. [Área]"
       
       EJEMPLOS DE TRANSFORMACIÓN:
       - Si encuentras: "Maestra en Ciencias de la Computación"
         → Devuelve: "Maestría en Ciencias de la Computación"
       
       - Si encuentras: "Doctor en Ciencias en Ingeniería Electrónica"
         → Devuelve: "Doctorado en Ciencias de Ing. Electrónica"
       
       - Si encuentras: "Maestra en Ciencias de Ingeniería Mecánica"
         → Devuelve: "Maestría en Ciencias de Ing. Mecánica"
       
       - Si encuentras: "Doctor en Ciencias en Ingeniería Mecatrónica"
         → Devuelve: "Doctorado en Ciencias en Ing. Mecatrónica"

    ### TEXTO DE ENTRADA (OCR)
    =========================================
    {text_content}
    =========================================

    ### SALIDA ESPERADA
    Responde ÚNICAMENTE con el objeto JSON final.
    {{
        "title": "EL TÍTULO EXACTO TAL CUAL APARECE",
        "author_name": "Nombre completo",
        "director": "Nombre del director",
        "codirector": "Nombre o null",
        "program": "Nombre normalizado del programa según instrucciones arriba",
        "publication_year": 2024,
        "abstract": "Texto completo del resumen o abstract"
    }}
    """

    payload = {
        # phi3.5:3.8b, gemma3:4b
        "model": "gemma3:4b", # O el modelo que tengas instalado (ej. 'mistral', 'llama2')
        "prompt": prompt,
        "system_instruction": system_instruction,
        "stream": False,  # False para esperar la respuesta completa de golpe
        "format": "json",  # Forzamos al modelo a estructurar la respuesta
        "options": {
            "temperature": 0.1,  # CRUCIAL: 0.1 hace al modelo "frío" y literal. Evita inventos.
            "num_ctx": 8192,     # Aumentamos memoria para leer las 8 páginas sin cortar texto.
            "top_k": 10,         # Reduce la probabilidad de elegir palabras raras.
            "top_p": 0.5         # Focaliza la respuesta en lo más probable.
        }
    }

    try:
        # 2. Petición HTTP POST al servidor local de Ollama
        response = requests.post(url, json=payload)
        response.raise_for_status() # Lanza error si la conexión falla
        
        # 3. Procesamiento de la respuesta
        result = response.json()
        print(result)
        generated_text = result.get('response', '')
        
        # 4. Convertir el texto (string) a Diccionario Python
        data = json.loads(generated_text)
        return data

    except requests.exceptions.ConnectionError:
        print("Error: No se pudo conectar con Ollama. Asegúrate de que la app esté corriendo.")
        return None
    except json.JSONDecodeError:
        print("Error: El modelo no devolvió un JSON válido.")
        return None
    except Exception as e:
        print(f"Ocurrió un error inesperado: {e}")
        return None