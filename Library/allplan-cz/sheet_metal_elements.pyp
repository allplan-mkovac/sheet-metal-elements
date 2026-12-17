<?xml version='1.0' encoding='UTF-8'?>
<Element xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:noNamespaceSchemaLocation="https://pythonparts.allplan.com/2026/schemas/PythonPart.xsd">
  <Script>
    <Name>allplan-cz\sheet_metal_elements.py</Name>
    <Title>Klempířské výrobky</Title>
    <Version>1.0</Version>
    <Interactor>False</Interactor>
    <ReadLastInput>True</ReadLastInput>
  </Script>
  <Constants>
    <Constant>
      <Name>CENTER_OF_GRAVITY</Name>
      <Value>1003</Value>
      <ValueType>Integer</ValueType>
    </Constant>
    <Constant>
      <Name>CENTER_OF_GRAVITY_SELECTED</Name>
      <Value>1004</Value>
      <ValueType>Integer</ValueType>
    </Constant>
    <Constant>
      <Name>READ_PROFILE</Name>
      <Value>1005</Value>
      <ValueType>Integer</ValueType>
    </Constant>
    <Constant>
      <Name>PROFILE_USE_LIBRARY</Name>
      <Value>2001</Value>
      <ValueType>Integer</ValueType>
    </Constant>
    <Constant>
      <Name>PROFILE_RECTANGLE</Name>
      <Value>2002</Value>
      <ValueType>Integer</ValueType>
    </Constant>
    <Constant>
      <Name>PROFILE_CIRCLE</Name>
      <Value>2003</Value>
      <ValueType>Integer</ValueType>
    </Constant>
    <Constant>
      <Name>CONTINUE_PATH</Name>
      <Value>3001</Value>
      <ValueType>Integer</ValueType>
    </Constant>
    <Constant>
      <Name>START_PATH</Name>
      <Value>3002</Value>
      <ValueType>Integer</ValueType>
    </Constant>
  </Constants>
  <Page>
    <Name>Page</Name>
    <Text/>
    <Parameters>

      <Parameter>
        <Name>Geometrie</Name>
        <Text>Geometrie profilu</Text>
        <TextId>1022</TextId>
        <ValueType>Expander</ValueType>
        <Parameters>
        <Parameter>
          <Name>ProfilePicture</Name>
          <Text>Náhled profilu</Text>
          <TextId>1037</TextId>
          <Value></Value>
          <Orientation>Middle</Orientation>
          <ValueType>Picture</ValueType>
          <HeightInRow>200</HeightInRow>
        </Parameter>

        <Parameter>
          <Name>ProfileTypeRow</Name>
          <Text>Profil</Text>
          <TextId>1051</TextId>
          <ValueType>Row</ValueType>
          <Parameters>
            <Parameter>
              <Name>ProfileUseLibrary</Name>
              <Text>From library</Text>
              <TextId>1102</TextId>
              <Value>15763</Value>
              <EventId>PROFILE_USE_LIBRARY</EventId>
              <ValueType>PictureResourceButton</ValueType>
            </Parameter>
            <Parameter>
              <Name>ProfileRectangle</Name>
              <Text>Rectangle</Text>
              <TextId>1103</TextId>
              <Value>10009</Value>
              <EventId>PROFILE_RECTANGLE</EventId>
              <ValueType>PictureResourceButton</ValueType>
            </Parameter>
            <Parameter>
              <Name>ProfileCircle</Name>
              <Text>Circle</Text>
              <TextId>1104</TextId>
              <Value>10055</Value>
              <EventId>PROFILE_CIRCLE</EventId>
              <ValueType>PictureResourceButton</ValueType>
            </Parameter>
          </Parameters>
        </Parameter>

        <Parameter>
          <Name>SymbolName</Name>
          <Text>Symbol</Text>
        <TextId>1023</TextId>
          <Value>std\Library\allplan-cz\profiles\Atika\oplechování atika 500mm.sym</Value>
          <ValueType>String</ValueType>
          <ValueDialog>SymbolDialog</ValueDialog>
          <Visible>ProfileMode == 0</Visible>
        </Parameter>
        <Parameter>
          <Name>CircleDiameter</Name>
          <Text>Průměr kruhu</Text>
          <TextId>1053</TextId>
          <Value>50</Value>
          <ValueType>Length</ValueType>
          <Visible>ProfileMode == 2</Visible>
        </Parameter>
        <Parameter>
            <Name>DefaultProfileWidth</Name>
            <Text>Výchozí šířka profilu</Text>
            <TextId>1048</TextId>
            <Value>200</Value>
            <ValueType>Length</ValueType>
            <Visible>ProfileMode == 1</Visible>
        </Parameter>
        <Parameter>
            <Name>DefaultProfileHeight</Name>
            <Text>Výchozí výška profilu</Text>
            <TextId>1049</TextId>
            <Value>20</Value>
            <ValueType>Length</ValueType>
            <Visible>ProfileMode == 1</Visible>
        </Parameter>
        <Parameter>
            <Name>Separator</Name>
            <ValueType>Separator</ValueType>
        </Parameter>

        <Parameter>
            <Name>RefPointButtonRow</Name>
            <Text>RefPointButton</Text>
            <TextId>1024</TextId>
            <ValueType>Row</ValueType>
            <Parameters>
              <Parameter>
                <Name>RefPointId</Name>
                <Text>Reference point index</Text>
                <TextId>1025</TextId>
                <Value>0</Value>
                <ValueType>RefPointButton</ValueType>
                <EnumList2>AllplanPalette.RefPointButtonType.eAllTenPositions</EnumList2>
              </Parameter>
              <Parameter>
                <Name>CenterOfGravity</Name>
                <Text>Center of gravity</Text>
                <TextId>1026</TextId>
                <Value>AllplanSettings.PictResPalette.eCenterOfGravity</Value>
                <EventId>CENTER_OF_GRAVITY</EventId>
                <ValueType>PictureResourceButton</ValueType>
                <Visible>RefPointId != 0</Visible>
              </Parameter>
              <Parameter>
                <Name>CenterOfGravitySelected</Name>
                <Text>Center of gravity selected</Text>
                <TextId>1027</TextId>
                <Value>AllplanSettings.PictResPalette.eCenterOfGravitySelected</Value>
                <EventId>CENTER_OF_GRAVITY_SELECTED</EventId>
                <ValueType>PictureResourceButton</ValueType>
                <Visible>RefPointId == 0</Visible>
              </Parameter>
            </Parameters>
        </Parameter>



        <Parameter>
            <Name>Offset_X</Name>
            <Text>Offset X</Text>
          <TextId>1028</TextId>
            <Value>0</Value>
            <ValueType>Length</ValueType>
        </Parameter>
        <Parameter>
            <Name>Offset_Y</Name>
            <Text>Offset Y</Text>
          <TextId>1029</TextId>
            <Value>0</Value>
            <ValueType>Length</ValueType>
        </Parameter>
        <Parameter>
            <Name>Mirror</Name>
            <Text>Zrcadlit profil</Text>
          <TextId>1030</TextId>
            <Value>False</Value>
            <ValueType>CheckBox</ValueType>
        </Parameter>
        <Parameter>
            <Name>MaxChordLength</Name>
            <Text>Délka polygonizace</Text>
          <TextId>1031</TextId>
            <Value>10</Value>
            <ValueType>Length</ValueType>
        </Parameter>


       </Parameters>
      </Parameter>

      <Parameter>
        <Name>Geometrie_trasy</Name>
        <Text>Geometrie trasy</Text>
        <TextId>1033</TextId>
        <ValueType>Expander</ValueType>
        <Parameters>
          <Parameter>
            <Name>Closed_path</Name>
            <Text>Uzavřená trasa</Text>
          <TextId>1044</TextId>
            <Value>False</Value>
            <ValueType>CheckBox</ValueType>
          </Parameter>
          <Parameter>
            <Name>ContinuePath</Name>
            <Text>Pokračovat v trase</Text>
            <TextId>1100</TextId>
            <Value>10010</Value>
            <EventId>CONTINUE_PATH</EventId>
            <ValueType>PictureResourceButton</ValueType>
            <Visible>False</Visible>
          </Parameter>
          <Parameter>
            <Name>StartPath</Name>
            <Text>Přidat před začátek</Text>
            <TextId>1101</TextId>
            <Value>10011</Value>
            <EventId>START_PATH</EventId>
            <ValueType>PictureResourceButton</ValueType>
            <Visible>False</Visible>
          </Parameter>
          <Parameter>
            <Name>StartPathHandleClickCounter</Name>
            <Text>StartPathHandleClickCounter</Text>
            <TextId>1105</TextId>
            <Value>0</Value>
            <ValueType>Integer</ValueType>
            <Visible>False</Visible>
          </Parameter>
          <Parameter>
            <Name>ContinuePathHandleClickCounter</Name>
            <Text>ContinuePathHandleClickCounter</Text>
            <TextId>1106</TextId>
            <Value>0</Value>
            <ValueType>Integer</ValueType>
            <Visible>False</Visible>
          </Parameter>
        <Parameter>
            <Name>Start_offset</Name>
            <Text>Start offset</Text>
            <TextId>1012</TextId>
            <Value>200</Value>
            <ValueType>Length</ValueType>
        </Parameter>
        <Parameter>
            <Name>Start_angle_horizontal</Name>
            <Text>Start angle horizontal</Text>
            <TextId>1034</TextId>
            <Value>0</Value>
            <MinValue>-89</MinValue>
            <MaxValue>89</MaxValue>
            <ValueType>Angle</ValueType>
        </Parameter>
        <Parameter>
            <Name>ShowEndpointHandles</Name>
            <Text>Switch endpoint/offset handles</Text>
            <TextId>1035</TextId>
            <Value>False</Value>
            <ValueType>CheckBox</ValueType>
            <!-- only visible when neither offset is active and path is open -->
            <!-- <Visible>Start_offset == 0 and End_offset == 0 and not Closed_path</Visible> -->
        </Parameter>

        <Parameter>
            <Name>End_offset</Name>
            <Text>End offset</Text>
            <TextId>1013</TextId>
            <Value>200</Value>
            <ValueType>Length</ValueType>
        </Parameter>
        <Parameter>
            <Name>End_angle_horizontal</Name>
            <Text>End angle horizontal</Text>
            <TextId>1036</TextId>
            <Value>0</Value>
            <MinValue>-89</MinValue>
            <MaxValue>89</MaxValue>
            <ValueType>Angle</ValueType>
        </Parameter>

        </Parameters>
      </Parameter>
        <Parameter>
          <Name>Format</Name>
          <Text>Format</Text>
          <TextId>1020</TextId>
          <ValueType>Expander</ValueType>
          <Parameters>
            <Parameter>
              <Name>CommonProp</Name>
              <Text/>
              <Value/>
              <ValueType>CommonProperties</ValueType>
            </Parameter>
            <Parameter>
              <Name>Surface</Name>
              <Text>Surface</Text>
          <TextId>1021</TextId>
              <Value/>
              <DisableButtonIsShown>True</DisableButtonIsShown>
              <ValueType>MaterialButton</ValueType>
            </Parameter>
          </Parameters>
        </Parameter>
      <Parameter>
          <Name>Atributy</Name>
          <Text>Atributy</Text>
          <TextId>1047</TextId>
          <ValueType>Expander</ValueType>
          <Parameters>
            <Parameter>
                <Name>Description</Name>
                <Text>Popis</Text>
                <TextId>1038</TextId>
                <Value></Value>
                <ValueType>Attribute</ValueType>
                <AttributeId>1448</AttributeId>
            </Parameter>
            <Parameter>
                <Name>IFC_predefined_type</Name>
                <Text>IFC predefined type</Text>
                <TextId>1039</TextId>
                <Value></Value>
                <ValueType>Attribute</ValueType>
                <AttributeId>1444</AttributeId>
            </Parameter>
            <Parameter>
                <Name>IFC_entity</Name>
                <Text>IFC entity</Text>
                <TextId>1040</TextId>
                <Value></Value>
                <ValueType>Attribute</ValueType>
                <AttributeId>684</AttributeId>
            </Parameter>
            <Parameter>
                <Name>Attribute_set_category</Name>
                <Text>Attribute set category</Text>
                <TextId>1041</TextId>
                <Value></Value>
                <ValueType>Attribute</ValueType>
                <AttributeId>18313</AttributeId>
            </Parameter>
            <Parameter>
                <Name>Attribute_set_object</Name>
                <Text>Attribute set object</Text>
                <TextId>1042</TextId>
                <Value></Value>
                <ValueType>Attribute</ValueType>
                <AttributeId>18358</AttributeId>
            </Parameter>
            <Parameter>
                <Name>DynamicAttributeList</Name>
                <Text>Attributes</Text>
          <TextId>1043</TextId>

                <Value>[(0,)]</Value><!--(1)!-->
                <ValueType>AttributeIdValue</ValueType>
                <ValueDialog>AttributeSelection</ValueDialog>
            </Parameter>
          </Parameters>
      </Parameter>
    </Parameters>
  </Page>
  <Page>
    <Name>__HiddenPage__</Name>
    <Text></Text>
    <Parameters>
        <Parameter>
          <Name>Ladeni</Name>
          <Text>Ladění</Text>
          <TextId>1032</TextId>
          <Value>False</Value>
          <ValueType>CheckBox</ValueType>
        </Parameter>
        <Parameter>
          <Name>ProfileMode</Name>
          <Text>Profile mode</Text>
          <TextId>1052</TextId>
          <Value>0</Value>
          <ValueType>Integer</ValueType>
        </Parameter>
        <Parameter>
            <Name>PolylinePoints</Name>
            <Text/>
            <Value>[_]</Value>
            <ValueType>Point3D</ValueType>
        </Parameter>
        <Parameter>
            <Name>PolylinePoints_local</Name>
            <Text/>
            <Value>[_]</Value>
            <ValueType>Point3D</ValueType>
        </Parameter>
        <Parameter>
            <Name>PolylinePoints_global</Name>
            <Text/>
            <Value>[_]</Value>
            <ValueType>Point3D</ValueType>
        </Parameter>
          <Parameter>
            <Name>ReferencePoint</Name>
            <Text/>
            <Value></Value>
            <ValueType>Point3D</ValueType>
        </Parameter>
        <Parameter>
          <Name>EnableZCoordinate</Name>
          <Text>Enable Z coordinates</Text>
          <TextId>1045</TextId>
          <Value>True</Value>
          <ValueType>CheckBox</ValueType>
        </Parameter>

        <Parameter>
            <Name>Start_angle_vertical</Name>
            <Text>Start angle vertical</Text>
            <TextId>1046</TextId>
            <Value>0</Value>
            <ValueType>Angle</ValueType>
        </Parameter>
        <Parameter>
            <Name>UseDefaultProfile</Name>
            <Text>Použít výchozí profil</Text>
            <TextId>1050</TextId>
            <Value>False</Value>
            <ValueType>CheckBox</ValueType>
        </Parameter>
    </Parameters>
</Page>
</Element>