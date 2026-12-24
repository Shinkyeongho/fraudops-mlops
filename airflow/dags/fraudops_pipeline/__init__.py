"""Retraining and drift monitoring code behind the two DAG files in the parent folder.

Layers, top to bottom. A module may import from its own layer and from the layers below it:

    requests, monitoring   what one DAG run does, and what is reported about it
    modeling               training, comparison and registration
    data                   MySQL rows, prepared snapshots and request folders
    rules                  settings, score policy, model contract and error codes of this project
    core                   files, times and MySQL connections; knows nothing about fraud or retraining

tests/test_pipeline_layers.py checks these directions.
"""
