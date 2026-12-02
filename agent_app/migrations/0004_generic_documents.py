from django.db import migrations, models


class Migration(migrations.Migration):
    """Turn the single-handbook schema into a generic uploaded-PDF schema."""

    dependencies = [
        ("agent_app", "0003_documentchunkmodel_embedding"),
    ]

    operations = [
        migrations.RenameModel("HandbookModel", "DocumentModel"),
        migrations.RenameField("DocumentChunkModel", "handbook", "document"),
        migrations.RenameField("DocumentChunkModel", "page_start", "page"),
        migrations.RemoveField("DocumentChunkModel", "page_end"),
        migrations.RemoveField("DocumentChunkModel", "section"),
        migrations.RemoveField("DocumentChunkModel", "embedding"),
        migrations.AlterField(
            model_name="documentmodel",
            name="file",
            field=models.FileField(upload_to="documents/"),
        ),
        migrations.AddField(
            model_name="documentmodel",
            name="original_filename",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="documentmodel",
            name="file_size",
            field=models.PositiveBigIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="documentmodel",
            name="total_chunks",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AlterModelOptions(
            name="documentmodel",
            options={"ordering": ["-created_at", "-id"]},
        ),
        migrations.AlterModelOptions(
            name="documentchunkmodel",
            options={"ordering": ["document", "chunk_index"]},
        ),
    ]
