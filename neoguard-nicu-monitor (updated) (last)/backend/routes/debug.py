import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from fastapi import APIRouter, HTTPException
from backend.db import influx_client
from backend import config
from backend.ml import model_loader

router = APIRouter()

@router.get("/api/debug/model-info")
def get_model_info():
    """Retrieve metadata and feature structures for both loaded ML models."""
    return model_loader.get_models_info()

@router.get("/api/debug/influx-schema")
def get_influx_schema():
    """
    Exposes discovered measurements and fields in the target InfluxDB bucket.
    Extremely useful for troubleshooting local simulation/hardware database structures.
    """
    client = influx_client.get_influx_client()
    query_api = client.query_api()
    
    measurements_query = f'''
    import "influxdata/influxdb/schema"
    schema.measurements(bucket: "{config.INFLUX_BUCKET}")
    '''
    
    result = []
    
    try:
        tables = query_api.query(measurements_query, org=config.INFLUX_ORG)
        measurements = []
        for table in tables:
            for record in table.records:
                measurements.append(record.get_value())
                
        for measurement in measurements:
            fields_query = f'''
            import "influxdata/influxdb/schema"
            schema.measurementFieldKeys(bucket: "{config.INFLUX_BUCKET}", measurement: "{measurement}")
            '''
            fields = []
            try:
                f_tables = query_api.query(fields_query, org=config.INFLUX_ORG)
                for f_table in f_tables:
                    for f_record in f_table.records:
                        fields.append(f_record.get_value())
            except Exception as fe:
                fields = [f"Error: {str(fe)}"]
                
            result.append({
                "measurement": measurement,
                "fields": fields
            })
            
        client.close()
        return {
            "bucket": config.INFLUX_BUCKET,
            "schema": result
        }
    except Exception as e:
        client.close()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to query database schema. Ensure InfluxDB is running and bucket exists. Error: {str(e)}"
        )
