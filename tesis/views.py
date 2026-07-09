from django.shortcuts import render
from django.urls import reverse_lazy
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import ListView, CreateView, UpdateView, DeleteView
from .models import Tesis
from .forms import TesisForm
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.http import JsonResponse
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile
from django.conf import settings
import os

# Importamos nuestros servicios de IA
from .services import extract_text_from_pdf, analyze_text_with_ollama, find_best_matching_program

# Create your views here.
# El decorador @login_required asegura que nadie entre aquí sin iniciar sesión
@login_required
def dashboard_view(request):
    return render(request, 'tesis/dashboard.html')

# 1. LISTAR TESIS (Read)
class TesisListView(LoginRequiredMixin, ListView):
    model = Tesis
    template_name = 'tesis/tesis_list.html'
    context_object_name = 'tesis'
    ordering = ['-created_at'] # Las más nuevas primero

# 2. CREAR TESIS MANUALMENTE (Create)
class TesisCreateView(LoginRequiredMixin, CreateView):
    model = Tesis
    form_class = TesisForm
    template_name = 'tesis/tesis_form.html'
    success_url = reverse_lazy('tesis_list') # Al terminar, nos manda a la lista

    # Este método es vital: Asigna automáticamente el usuario que está logueado
    def form_valid(self, form):
        form.instance.uploaded_by = self.request.user
        return super().form_valid(form)

# 3. EDITAR TESIS (Update)
class TesisUpdateView(LoginRequiredMixin, UpdateView):
    model = Tesis
    form_class = TesisForm
    template_name = 'tesis/tesis_form.html' # Reutilizamos el mismo template de crear
    success_url = reverse_lazy('tesis_list')

# 4. ELIMINAR TESIS (Delete)
class TesisDeleteView(LoginRequiredMixin, DeleteView):
    model = Tesis
    template_name = 'tesis/tesis_confirm_delete.html'
    success_url = reverse_lazy('tesis_list')

# --- VISTA API PARA IA ---

@login_required
@require_POST
def analyze_pdf_view(request):
    """
    Recibe un archivo PDF vía AJAX, lo procesa con Ollama y devuelve los datos en JSON.
    """
    try:
        # 1. Verificar que venga un archivo
        if 'pdf_file' not in request.FILES:
            return JsonResponse({'error': 'No se proporcionó ningún archivo'}, status=400)

        pdf_file = request.FILES['pdf_file']
        
        # 2. Guardar el archivo temporalmente en el disco
        # PyMuPDF necesita una ruta física (path) para trabajar bien
        path = default_storage.save(f"temp/{pdf_file.name}", ContentFile(pdf_file.read()))
        full_path = os.path.join(settings.MEDIA_ROOT, path)

        try:
            # 3. Paso A: Extraer texto crudo (PyMuPDF)
            raw_text = extract_text_from_pdf(full_path)
            
            if not raw_text:
                return JsonResponse({'error': 'No se pudo extraer texto del PDF (quizás es una imagen escaneada).'}, status=400)

            # 4. Paso B: Analizar con IA (Ollama/Phi-3.5)
            ai_data = analyze_text_with_ollama(raw_text)
            
            if not ai_data:
                return JsonResponse({'error': 'La IA no pudo procesar el texto.'}, status=500)

            # 5. Procesar el campo 'program' para convertirlo de nombre a ID
            program_name = ai_data.get('program')
            if program_name:
                program_obj = find_best_matching_program(program_name)
                if program_obj:
                    # Reemplazar el nombre del programa por su ID para el frontend
                    ai_data['program'] = program_obj.id
                    ai_data['program_name'] = program_obj.name  # También enviamos el nombre para depuración
                else:
                    # Si no encuentra coincidencia, dejar el campo vacío
                    ai_data['program'] = None
                    ai_data['program_name'] = None

            # 6. Éxito: Devolver los datos al Frontend
            return JsonResponse(ai_data)

        finally:
            # 6. Limpieza: Borrar el archivo temporal pase lo que pase
            # No queremos llenar el disco de archivos temporales basura
            if os.path.exists(full_path):
                os.remove(full_path)
            # También limpiamos la referencia en default_storage si es necesario
            default_storage.delete(path)

    except Exception as e:
        print(f"Error en analyze_pdf_view: {e}")
        return JsonResponse({'error': str(e)}, status=500)